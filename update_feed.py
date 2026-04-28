"""
Regenera feed.xml a partir de episodes_db.json y lo sube al release.

Pensado para correr en GitHub Actions con cron diario:
- No necesita los M4A locales.
- Solo requiere `gh` CLI autenticado (en CI viene con GITHUB_TOKEN) y feedgen.
- Excluye items con pub_date futura (drip release).

Uso local: `py update_feed.py`
Uso CI: `python update_feed.py` con env GH_TOKEN ya seteado.
"""
import json
import os
import sys
import urllib.request
import subprocess
from pathlib import Path
from datetime import datetime, timezone

try:
    from feedgen.feed import FeedGenerator
except ImportError:
    print("Falta feedgen. Instala: pip install feedgen lxml")
    sys.exit(1)


REPO = os.getenv("PODCAST_REPO") or "RogerCaritjCosta/ia-sobre-podcast"
TAG = os.getenv("PODCAST_TAG") or "podcast"
SCRIPT_DIR = Path(__file__).parent


def asset_url(asset_name: str) -> str:
    return f"https://github.com/{REPO}/releases/download/{TAG}/{asset_name}"


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "update-feed-bot"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def main() -> None:
    print(f"Repo: {REPO} | Tag: {TAG}")
    print()

    print("Descargando episodes_db.json y podcast_config.json del release...")
    db = fetch_json(asset_url("episodes_db.json"))
    cfg = fetch_json(asset_url("podcast_config.json"))
    pod = cfg["podcast"]

    now = datetime.now(timezone.utc)
    print(f"Hora actual UTC: {now.isoformat()}")
    cover_url = asset_url(cfg["github"]["cover_filename"])

    fg = FeedGenerator()
    fg.load_extension("podcast")
    fg.title(pod["title"])
    fg.description(pod["description"])
    fg.link(href=f"https://github.com/{REPO}", rel="alternate")
    fg.link(href=asset_url("feed.xml"), rel="self")
    fg.language(pod["language"])
    fg.author({"name": pod["author"], "email": pod["email"]})
    fg.copyright(pod.get("copyright", ""))
    fg.image(cover_url)

    fg.podcast.itunes_author(pod["author"])
    fg.podcast.itunes_summary(pod["description"])
    fg.podcast.itunes_subtitle(pod.get("subtitle", ""))
    fg.podcast.itunes_owner(name=pod["author"], email=pod["email"])
    fg.podcast.itunes_image(cover_url)
    fg.podcast.itunes_explicit("yes" if pod.get("explicit") else "no")
    fg.podcast.itunes_category(pod["category"], pod.get("subcategory"))

    eligible = []
    for guid, entry in db.items():
        pub = datetime.fromisoformat(entry["pub_date"])
        if pub > now:
            continue
        if not all(k in entry for k in ("tematica", "titulo", "parte", "total", "size", "duration", "mime")):
            print(f"  AVISO: entrada incompleta {guid} ({entry.get('asset')}). Saltando.")
            continue
        eligible.append((guid, entry, pub))

    eligible.sort(key=lambda x: x[2], reverse=True)
    print(f"Episodios elegibles (pub_date <= now): {len(eligible)} / {len(db)}")

    for guid, entry, pub in eligible:
        fe = fg.add_entry()
        fe.id(guid)
        if entry["total"] > 1:
            ep_title = f"[{entry['tematica']}] {entry['titulo']} ({entry['parte']}/{entry['total']})"
            default_desc = (
                f"{entry['titulo']}. Parte {entry['parte']} de {entry['total']} "
                f"de la serie '{entry['tematica']}'."
            )
        else:
            ep_title = f"[{entry['tematica']}] {entry['titulo']}"
            default_desc = f"{entry['titulo']}. Tema: {entry['tematica']}."
        fe.title(ep_title[:200])
        fe.description(entry.get("description") or default_desc)
        fe.enclosure(asset_url(entry["asset"]), str(entry["size"]), entry["mime"])
        fe.pubDate(pub)
        if entry.get("duration", 0) > 0:
            fe.podcast.itunes_duration(entry["duration"])
        fe.podcast.itunes_episode(entry["parte"])
        fe.podcast.itunes_title(entry["titulo"])
        fe.podcast.itunes_explicit("yes" if pod.get("explicit") else "no")

    feed_path = SCRIPT_DIR / "feed.xml"
    fg.rss_file(str(feed_path), pretty=True)
    print(f"feed.xml escrito ({feed_path.stat().st_size} bytes, {len(eligible)} items)")

    print(f"Subiendo feed.xml al release {TAG}...")
    subprocess.run(
        ["gh", "release", "upload", TAG, str(feed_path), "--clobber", "--repo", REPO],
        check=True,
    )
    print("OK.")


if __name__ == "__main__":
    main()
