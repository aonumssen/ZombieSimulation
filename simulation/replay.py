"""Export actual simulation frames as a portable HTML observation dashboard."""

from dataclasses import asdict
import json
from pathlib import Path


def export_replay(simulation, path):
    web = Path(__file__).resolve().parent.parent / "web"
    frames = []
    while True:
        snapshot = simulation.snapshot()
        frames.append({
            "tick": snapshot["tick"], "status": snapshot["status"],
            "counts": snapshot["counts"], "events": snapshot["events"],
            "agents": [{k: a[k] for k in ("id", "x", "y", "state")}
                       for a in snapshot["agents"]],
        })
        if simulation.status != "active":
            break
        simulation.step()
    data = json.dumps({"config": asdict(simulation.config), "frames": frames},
                      separators=(",", ":")).replace("<", "\\u003c")
    page = (web / "index.html").read_text(encoding="utf-8")
    page = page.replace('<link rel="stylesheet" href="/style.css">',
                        "<style>" + (web / "style.css").read_text(encoding="utf-8") + "</style>")
    page = page.replace('<script src="/app.js" defer></script>', "")
    page = page.replace("</body>", f"<script>window.SIMULATION_REPLAY={data};</script>"
                        + "<script>" + (web / "app.js").read_text(encoding="utf-8")
                        + "</script></body>")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
