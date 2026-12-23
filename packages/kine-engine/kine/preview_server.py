"""Low-Latency Interactive Preview Server for KINE-SSA v4.0.

Pure Python stdlib `http.server.ThreadingHTTPServer` serving:
- `GET /health` -> JSON `{"status": "ok", "fps": ..., "duration": ..., "width": ..., "height": ..., "physics": ...}`
- `GET /manifest` -> JSON QA manifest (computed via `verify_program` and cached in memory)
- `GET /frame?t=1.5&scale=0.333&quality=80` -> fast JPEG bytes with thread-safe in-memory LRU cache
  for < 25 ms repeat/scrubbing latency.
- `GET /physics?t=1.5[&id=<traj_id>]` -> deterministic `PhysicsCheckpointPool` state evaluation
  for scenes containing `traj` entities.
"""

from __future__ import annotations

import io
import json
import threading
import time
from collections import OrderedDict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import parse_qs, urlparse

from PIL import Image

from .audio import AudioFeatureTrack
from .dag import CompiledGraph, compile_graph
from .dsl import KineProgram, parse_kine
from .particles import PhysicsCheckpointPool, RigidBodyInit
from .qa_engine import verify_program
from .rasterizer import render_frame_rgb8


class _LRUFrameCache:
    """Thread-safe in-memory LRU cache for encoded JPEG frame bytes."""

    def __init__(self, max_entries: int = 256) -> None:
        self._max_entries = max(1, int(max_entries))
        self._lock = threading.Lock()
        self._store: OrderedDict[Tuple[float, float, int], bytes] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key: Tuple[float, float, int]) -> Optional[bytes]:
        with self._lock:
            val = self._store.get(key)
            if val is not None:
                self._store.move_to_end(key)
                self.hits += 1
                return val
            self.misses += 1
            return None

    def put(self, key: Tuple[float, float, int], data: bytes) -> None:
        with self._lock:
            self._store[key] = data
            self._store.move_to_end(key)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._store)


class _PreviewState:
    """Shared read-only compiled graph, cached QA manifest, LRU frame cache, and physics checkpoint pools."""

    def __init__(
        self,
        graph: CompiledGraph,
        audio_track: Optional[AudioFeatureTrack] = None,
        max_cache_entries: int = 256,
    ) -> None:
        self.graph = graph
        self.audio_track = audio_track
        self.frame_cache = _LRUFrameCache(max_entries=max_cache_entries)
        self._manifest_lock = threading.Lock()
        self._manifest_bytes: Optional[bytes] = None
        self._physics_lock = threading.Lock()
        self._traj_entities: List[str] = [
            eid for eid, ent in graph.program.entities.items() if ent.kind == "traj"
        ]
        self._physics_pools: Dict[str, PhysicsCheckpointPool] = self._build_physics_pools(graph)

    @staticmethod
    def _build_physics_pools(graph: CompiledGraph) -> Dict[str, PhysicsCheckpointPool]:
        pools: Dict[str, PhysicsCheckpointPool] = {}
        for eid, ent in graph.program.entities.items():
            if ent.kind != "traj":
                continue
            track_entry = graph.kbin_tracks.get(eid)
            bodies: List[RigidBodyInit] = []
            radius = float(ent.props.get("radius", 35.0))
            mass = float(ent.props.get("mass", 1.0))
            bounce = float(ent.props.get("bounce", 0.55))
            gravity_y = float(ent.props.get("gravity_y", -980.0))
            floor_y = float(ent.props.get("floor_y", -420.0))
            if track_entry is not None:
                _fps, arr = track_entry
                if arr.ndim == 3 and arr.shape[0] > 0 and arr.shape[1] > 0 and arr.shape[2] >= 4:
                    f0 = arr[0]
                    for idx in range(arr.shape[1]):
                        bodies.append(
                            RigidBodyInit(
                                body_id=idx + 1,
                                x=float(f0[idx, 0]),
                                y=float(f0[idx, 1]),
                                vx=float(f0[idx, 2]),
                                vy=float(f0[idx, 3]),
                                radius=radius,
                                mass=mass,
                                bounce=bounce,
                            )
                        )
            pools[eid] = PhysicsCheckpointPool(bodies, gravity_y=gravity_y, floor_y=floor_y)
        return pools

    def physics_telemetry(self) -> Dict[str, Any]:
        with self._physics_lock:
            return {
                "has_traj": bool(self._traj_entities),
                "traj_entities": list(self._traj_entities),
                "checkpoint_pool_ready": bool(self._physics_pools),
                "pools": {
                    eid: {
                        "bodies": len(pool.rad),
                        "hz": pool.hz,
                        "checkpoints_cached": len(pool._checkpoints),
                    }
                    for eid, pool in self._physics_pools.items()
                },
            }

    def eval_physics(self, t: float, entity_id: Optional[str] = None) -> Dict[str, Any]:
        t0 = time.perf_counter()
        dur = max(0.0, float(self.graph.program.duration))
        t_clamped = max(0.0, min(dur, float(t)))
        with self._physics_lock:
            target_ids = (
                [entity_id]
                if entity_id is not None and entity_id in self._physics_pools
                else list(self._physics_pools.keys())
            )
            states: Dict[str, Any] = {}
            for eid in target_ids:
                pool = self._physics_pools[eid]
                arr = pool.state_at(t_clamped)
                states[eid] = {
                    "hz": pool.hz,
                    "checkpoints_cached": len(pool._checkpoints),
                    "bodies": [
                        {
                            "body_id": i + 1,
                            "x": round(float(arr[i, 0]), 4),
                            "y": round(float(arr[i, 1]), 4),
                            "vx": round(float(arr[i, 2]), 4),
                            "vy": round(float(arr[i, 3]), 4),
                        }
                        for i in range(arr.shape[0])
                    ],
                }
            return {
                "t": round(t_clamped, 6),
                "has_traj": bool(self._traj_entities),
                "checkpoint_pool_ready": bool(self._physics_pools),
                "traj_entities": list(self._traj_entities),
                "entities": states,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 3),
            }

    def get_manifest_bytes(self) -> bytes:
        with self._manifest_lock:
            if self._manifest_bytes is None:
                manifest = verify_program(self.graph, audio_track=self.audio_track)
                self._manifest_bytes = json.dumps(manifest, separators=(",", ":")).encode("utf-8")
            return self._manifest_bytes

    def render_jpeg(self, t: float, scale: float, quality: int) -> Tuple[bytes, bool, float]:
        """Return (jpeg_bytes, is_cache_hit, elapsed_ms)."""
        t0 = time.perf_counter()
        dur = max(0.0, float(self.graph.program.duration))
        t_clamped = max(0.0, min(dur, float(t)))
        scale_clamped = max(0.05, min(2.0, float(scale)))
        qual_clamped = max(10, min(95, int(quality)))

        key = (round(t_clamped, 4), round(scale_clamped, 4), qual_clamped)
        cached = self.frame_cache.get(key)
        if cached is not None:
            return (cached, True, (time.perf_counter() - t0) * 1000.0)

        rgb = render_frame_rgb8(
            self.graph,
            t_clamped,
            scale=scale_clamped,
            audio_track=self.audio_track,
        )
        buf = io.BytesIO()
        Image.fromarray(rgb, mode="RGB").save(buf, format="JPEG", quality=qual_clamped)
        jpeg_bytes = buf.getvalue()
        self.frame_cache.put(key, jpeg_bytes)
        return (jpeg_bytes, False, (time.perf_counter() - t0) * 1000.0)


def _make_handler(state: _PreviewState, quiet: bool = True) -> type[BaseHTTPRequestHandler]:
    class KinePreviewHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            if not quiet:
                super().log_message(format, *args)

        def _send_bytes(
            self,
            status: int,
            content_type: str,
            body: bytes,
            extra_headers: Optional[Dict[str, str]] = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            if extra_headers:
                for k, v in extra_headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/health":
                prog = state.graph.program
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "fps": prog.fps,
                        "duration": prog.duration,
                        "width": prog.width,
                        "height": prog.height,
                        "cache_entries": len(state.frame_cache),
                        "physics": state.physics_telemetry(),
                    },
                )
                return

            if path == "/manifest":
                body = state.get_manifest_bytes()
                self._send_bytes(HTTPStatus.OK, "application/json; charset=utf-8", body)
                return

            if path == "/physics":
                qs = parse_qs(parsed.query)
                try:
                    t_val = float(qs.get("t", ["0.0"])[0])
                except (ValueError, IndexError) as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid_parameter", "detail": str(exc)},
                    )
                    return
                eid_list = qs.get("id")
                entity_id = eid_list[0].lstrip("#") if eid_list else None
                payload = state.eval_physics(t_val, entity_id=entity_id)
                self._send_json(HTTPStatus.OK, payload)
                return

            if path == "/frame":
                qs = parse_qs(parsed.query)
                try:
                    t_val = float(qs.get("t", ["0.0"])[0])
                    scale_val = float(qs.get("scale", ["0.333"])[0])
                    quality_val = int(qs.get("quality", ["80"])[0])
                except (ValueError, IndexError) as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid_parameter", "detail": str(exc)},
                    )
                    return

                jpeg_bytes, hit, elapsed_ms = state.render_jpeg(t_val, scale_val, quality_val)
                self._send_bytes(
                    HTTPStatus.OK,
                    "image/jpeg",
                    jpeg_bytes,
                    extra_headers={
                        "X-Cache": "HIT" if hit else "MISS",
                        "X-Render-Ms": f"{elapsed_ms:.2f}",
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found", "path": path})

    return KinePreviewHandler


class PreviewServerHandle:
    """Handle for a running background `ThreadingHTTPServer` with clean shutdown."""

    def __init__(
        self,
        server: ThreadingHTTPServer,
        thread: threading.Thread,
        state: _PreviewState,
    ) -> None:
        self.server = server
        self.thread = thread
        self.state = state
        self._closed = False

    @property
    def host(self) -> str:
        return str(self.server.server_address[0])

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def shutdown(self) -> None:
        """Stop the HTTP server, release its socket, and join the background thread."""
        if self._closed:
            return
        self._closed = True
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3.0)

    def stop(self) -> None:
        self.shutdown()

    def close(self) -> None:
        self.shutdown()

    def __enter__(self) -> "PreviewServerHandle":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.shutdown()


def _resolve_graph(
    kine_source: Union[str, Path, KineProgram, CompiledGraph],
    base_dir: Optional[Path] = None,
) -> CompiledGraph:
    if isinstance(kine_source, CompiledGraph):
        return kine_source
    if isinstance(kine_source, KineProgram):
        return compile_graph(kine_source, base_dir=base_dir)
    if isinstance(kine_source, Path):
        src = kine_source.read_text(encoding="utf-8")
        bdir = base_dir if base_dir is not None else kine_source.parent
        return compile_graph(parse_kine(src, base_dir=bdir), base_dir=bdir)
    prog = parse_kine(str(kine_source), base_dir=base_dir)
    return compile_graph(prog, base_dir=base_dir)


def start_preview_server(
    kine_source: Union[str, Path, KineProgram, CompiledGraph],
    host: str = "127.0.0.1",
    port: int = 0,
    base_dir: Optional[Path] = None,
    audio_track: Optional[AudioFeatureTrack] = None,
    max_cache_entries: int = 256,
    quiet: bool = True,
) -> PreviewServerHandle:
    """Start a threaded low-latency KINE-SSA v4 preview server.

    Supports ephemeral `port=0` for automated testing and clean `.shutdown()`.
    """
    graph = _resolve_graph(kine_source, base_dir=base_dir)
    state = _PreviewState(graph, audio_track=audio_track, max_cache_entries=max_cache_entries)
    handler_cls = _make_handler(state, quiet=quiet)

    class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

    httpd = _ReusableThreadingHTTPServer((host, port), handler_cls)
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    return PreviewServerHandle(httpd, thread, state)
