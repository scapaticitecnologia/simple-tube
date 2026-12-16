"""
Cinematic Media Engine para Simple-Tube
Direção de fotografia com IA generativa (Pollinations Flux), clipes de vídeo MP4 reais da NASA,
fotografia científica do Wikimedia Commons e fallback procedural anti-404.
"""

import io
import os
import re
import json
import time
import hashlib
import urllib.error
import urllib.parse
import urllib.request
from PIL import Image

from media.fallback_visuals import is_valid_image, generate_cosmic_artwork

USER_AGENT = "SimpleTube-CinematicEngine/2.0 (https://github.com/scapaticitecnologia/simple-tube)"
AI_MIN_INTERVAL_SEC = 16.0
_AI_DISABLED = False
_AI_LAST_CALL = 0.0


def is_valid_video(path: str, min_bytes: int = 100_000) -> bool:
    """Valida se o arquivo de vídeo MP4 existe e possui tamanho mínimo saudável."""
    return os.path.exists(path) and os.path.getsize(path) >= min_bytes


def build_cinematic_prompt(
    scene: dict,
    project_title: str,
    scene_idx: int = 0,
    is_vertical: bool = False,
) -> str:
    """Constrói um prompt de direção de fotografia cinematográfica alinhado à narrativa da cena."""
    headline = (scene.get("headline") or "").strip()
    visual_theme = (scene.get("visual_theme") or "").strip()
    narration = (scene.get("narration") or "").strip()
    scene_type = (scene.get("type") or "investigation").strip().lower()

    mood_map = {
        "hook": "dramatic high-contrast opening shot, volumetric rim lighting, awe-inspiring scale, anamorphic lens flare",
        "investigation": "scientific documentary cinematography, crisp architectural detail, deep atmospheric depth, moody cyan and amber lighting",
        "revelation": "breathtaking revelation shot, golden and electric cyan glow, ultra-detailed textures, sharp focus",
        "climax": "epic cosmic climax, intense energy dynamics, dramatic chiaroscuro, IMAX 70mm film look",
        "cta": "vast serene cosmic horizon, inspiring infinite perspective, deep twilight blues and subtle starlight",
    }
    mood = mood_map.get(scene_type, mood_map["investigation"])
    framing = "vertical 9:16 composition, centered hero subject" if is_vertical else "widescreen 16:9 cinema composition, rule of thirds"

    narrative_hint = ""
    if narration:
        words = [w for w in narration.replace("\n", " ").split() if len(w) > 3][:18]
        narrative_hint = " ".join(words)

    core_subject = visual_theme or headline or project_title
    prompt = (
        f"Photorealistic cinema still, {core_subject}. "
        f"Context: {project_title}. {headline}. {narrative_hint}. "
        f"{mood}, {framing}, photorealistic 8k, hyper-detailed, Unreal Engine 5 realism, "
        f"film grain, no text, no subtitles, no watermark, no UI, no letters"
    )
    return prompt[:480]


def generate_ai_image(
    prompt: str,
    out_path: str,
    width: int = 1920,
    height: int = 1080,
    seed: int = 42,
) -> bool:
    """Gera imagem cinematográfica inédita via Pollinations.ai (respeitando limite anônimo e com disjuntor)."""
    global _AI_DISABLED, _AI_LAST_CALL
    if _AI_DISABLED:
        return False
    encoded = urllib.parse.quote(prompt, safe="")
    gen_w = 1088 if width < height else 1280
    gen_h = 1920 if width < height else 720
    url = f"https://image.pollinations.ai/prompt/{encoded}?width={gen_w}&height={gen_h}&seed={seed}&nologo=true"

    for attempt in range(1, 3):
        wait = AI_MIN_INTERVAL_SEC - (time.time() - _AI_LAST_CALL)
        if wait > 0:
            time.sleep(wait)
        try:
            _AI_LAST_CALL = time.time()
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            img = img.resize((width, height), Image.Resampling.LANCZOS)
            os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
            img.save(out_path, format="JPEG", quality=94)
            if is_valid_image(out_path):
                return True
        except urllib.error.HTTPError as http_err:
            if http_err.code in (401, 402, 403):
                _AI_DISABLED = True
                print(f"[MEDIA IA] ⛔ Gerador IA recusou ({http_err.code}). Desativado nesta execução; usando acervo real.", flush=True)
                return False
            print(f"[MEDIA IA] ⚠️ Tentativa {attempt} falhou ({http_err.code}).", flush=True)
        except Exception as exc:
            print(f"[MEDIA IA] ⚠️ Tentativa {attempt} falhou ({exc}).", flush=True)
    return False


_STOP_QUERY_WORDS = {
    "nasa", "webb", "hubble", "8k", "4k", "with", "the", "and", "of", "in", "on", "from", "into",
    "for", "that", "this", "over", "under", "towards", "showing", "artist", "concept", "image",
    "close", "closeup", "macro", "extreme", "detailed", "view", "full", "high", "resolution",
    "visualization", "illustration", "render", "realistic", "futuristic", "photorealistic",
    "background", "backdrop", "dark", "void", "softly", "faint", "glowing", "bright", "intense",
    "golden", "orange", "blue", "yellow", "red", "fiery", "massive", "rapidly", "cosmic", "deep",
    "outer", "gradient", "pattern", "abstract", "cinematic", "dramatic",
}

GLOBAL_USED_MEDIA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "global_used_media.json")


def load_global_used_urls() -> set:
    """Carrega histórico persistente de URLs de mídia já usadas em qualquer vídeo para evitar fotos repetidas."""
    urls = set()
    if os.path.exists(GLOBAL_USED_MEDIA_FILE):
        try:
            with open(GLOBAL_USED_MEDIA_FILE, "r", encoding="utf-8") as f:
                urls.update(json.load(f))
        except Exception:
            pass
    return urls


def save_global_used_urls(urls: set, max_keep: int = 1200):
    """Persiste URLs já usadas para impedir repetição de imagens entre episódios."""
    try:
        os.makedirs(os.path.dirname(GLOBAL_USED_MEDIA_FILE), exist_ok=True)
        with open(GLOBAL_USED_MEDIA_FILE, "w", encoding="utf-8") as f:
            json.dump(list(urls)[-max_keep:], f, indent=2)
    except Exception:
        pass


def _query_keywords(query: str) -> list:
    return [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2 and w not in _STOP_QUERY_WORDS]


def _relevance(query: str, text: str) -> int:
    text_l = (text or "").lower()
    return sum(1 for k in _query_keywords(query) if k in text_l)


def _sub_queries(query: str) -> list:
    kws = _query_keywords(query)
    subs = []
    # Prioriza consultas curtas (2 a 4 termos concretos) que realmente retornam fotos exatas em APIs científicas
    if len(kws) >= 4:
        subs.append(" ".join(kws[:4]))
    if len(kws) >= 3:
        subs.append(" ".join(kws[:3]))
    if len(kws) >= 2:
        subs.append(" ".join(kws[:2]))
    if len(kws) >= 4:
        subs.append(" ".join(kws[-3:]))
    if len(query.split()) <= 5:
        subs.insert(0, query)
    if not subs and query.strip():
        subs.append(query.strip())
    seen, out = set(), []
    for s in subs:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def fetch_nasa_video_clip(
    query: str,
    out_mp4_path: str,
    used_urls: set,
    max_mb: float = 24.0,
) -> bool:
    """Busca e baixa um clipe MP4 real da NASA, exigindo relevância temática comprovada no título/descrição."""
    attempts = _sub_queries(query)[:3]

    for q in attempts:
        search_url = f"https://images-api.nasa.gov/search?q={urllib.parse.quote(q)}&media_type=video"
        try:
            req = urllib.request.Request(search_url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            items = data.get("collection", {}).get("items", [])
            for item in items[:12]:
                href = item.get("href")
                if not href:
                    continue
                meta = (item.get("data") or [{}])[0]
                meta_text = f"{meta.get('title', '')} {' '.join(meta.get('keywords', []) or [])}"
                # Evita entrevistas, coletivas e vídeos sem relação direta com a cena
                if _relevance(query, meta_text) < 2 or re.search(r"interview|briefing|conference|talk|podcast|webinar|q&a", meta_text, re.I):
                    continue
                try:
                    m_req = urllib.request.Request(href, headers={"User-Agent": USER_AGENT})
                    with urllib.request.urlopen(m_req, timeout=12) as m_resp:
                        assets = json.loads(m_resp.read().decode("utf-8"))
                    mp4s = [a for a in assets if isinstance(a, str) and a.lower().endswith(".mp4")]
                    chosen = None
                    for pref in ["~medium.mp4", "~small.mp4", "~large.mp4", "~orig.mp4"]:
                        for candidate in mp4s:
                            if pref in candidate and candidate not in used_urls:
                                chosen = candidate
                                break
                        if chosen:
                            break
                    if not chosen:
                        continue

                    head_req = urllib.request.Request(chosen, method="HEAD", headers={"User-Agent": USER_AGENT})
                    try:
                        with urllib.request.urlopen(head_req, timeout=10) as h_resp:
                            cl = int(h_resp.headers.get("Content-Length", "0") or 0)
                            if cl > max_mb * 1024 * 1024:
                                continue
                    except Exception:
                        pass

                    dl_req = urllib.request.Request(chosen, headers={"User-Agent": USER_AGENT})
                    with urllib.request.urlopen(dl_req, timeout=45) as v_resp:
                        video_bytes = v_resp.read()
                    if len(video_bytes) < 100_000 or len(video_bytes) > max_mb * 1024 * 1024:
                        continue

                    os.makedirs(os.path.dirname(os.path.abspath(out_mp4_path)), exist_ok=True)
                    with open(out_mp4_path, "wb") as vf:
                        vf.write(video_bytes)
                    if is_valid_video(out_mp4_path):
                        used_urls.add(chosen)
                        return True
                except Exception:
                    continue
        except Exception:
            continue
    return False


def fetch_wikimedia_image(
    query: str,
    out_path: str,
    used_urls: set,
    width: int = 1920,
    height: int = 1080,
) -> bool:
    """Busca fotografia científica/tecnológica real em alta resolução no Wikimedia Commons (com relevância)."""
    for q in _sub_queries(query)[1:] or [query]:
        if _fetch_wikimedia_single(q, query, out_path, used_urls, width, height):
            return True
    return False


_BANNED_PHOTO_TERMS = re.compile(
    r"conference|press|podium|speech|stage|award|ceremony|portrait|meeting|panel|interview|briefing|crowd|audience|poster|flyer|brochure|plaque|handshake|ribbon",
    re.I,
)


def _fetch_wikimedia_single(q: str, full_query: str, out_path: str, used_urls: set, width: int, height: int) -> bool:
    params = urllib.parse.urlencode({
        "action": "query",
        "generator": "search",
        "gsrsearch": q,
        "gsrnamespace": 6,
        "gsrlimit": 10,
        "prop": "imageinfo",
        "iiprop": "url|mime|size",
        "format": "json",
    })
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        pages = list((data.get("query") or {}).get("pages", {}).values())
        for page in pages:
            page_title = page.get("title", "")
            if _relevance(full_query, page_title) < 1 or _BANNED_PHOTO_TERMS.search(page_title):
                continue
            info = (page.get("imageinfo") or [{}])[0]
            img_url = info.get("url")
            mime = info.get("mime", "")
            w = info.get("width", 0)
            h = info.get("height", 0)
            if not img_url or img_url in used_urls or mime not in ("image/jpeg", "image/png") or w < 1000 or h < 560:
                continue
            try:
                dl_req = urllib.request.Request(img_url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(dl_req, timeout=25) as r:
                    img = Image.open(io.BytesIO(r.read())).convert("RGB")
                img = _center_crop_resize(img, width, height)
                os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
                img.save(out_path, format="JPEG", quality=94)
                if is_valid_image(out_path):
                    used_urls.add(img_url)
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def fetch_openverse_image(
    query: str,
    out_path: str,
    used_urls: set,
    width: int = 1920,
    height: int = 1080,
) -> bool:
    """Busca fotografia/ilustração científica em alta resolução no Openverse (Creative Commons, sem API key)."""
    for q in _sub_queries(query)[:3]:
        params = urllib.parse.urlencode({
            "q": q,
            "page_size": 10,
            "mature": "false",
        })
        url = f"https://api.openverse.org/v1/images/?{params}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for item in data.get("results", []):
                title = item.get("title") or ""
                img_url = item.get("url")
                w = item.get("width") or 0
                h = item.get("height") or 0
                if not img_url or img_url in used_urls or w < 1000 or h < 560:
                    continue
                if _relevance(query, title) < 1 or _BANNED_PHOTO_TERMS.search(title):
                    continue
                try:
                    dl_req = urllib.request.Request(img_url, headers={"User-Agent": USER_AGENT})
                    with urllib.request.urlopen(dl_req, timeout=20) as r:
                        img = Image.open(io.BytesIO(r.read())).convert("RGB")
                    if img.size[0] < 1000 or img.size[1] < 560:
                        continue
                    img = _center_crop_resize(img, width, height)
                    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
                    img.save(out_path, format="JPEG", quality=94)
                    if is_valid_image(out_path):
                        used_urls.add(img_url)
                        return True
                except Exception:
                    continue
        except Exception:
            continue
    return False


def _center_crop_resize(img: Image.Image, target_width: int, target_height: int) -> Image.Image:
    orig_w, orig_h = img.size
    target_ratio = target_width / target_height
    orig_ratio = orig_w / orig_h
    if orig_ratio > target_ratio:
        new_w = int(orig_h * target_ratio)
        left = (orig_w - new_w) // 2
        img = img.crop((left, 0, left + new_w, orig_h))
    else:
        new_h = int(orig_w / target_ratio)
        top = (orig_h - new_h) // 2
        img = img.crop((0, top, orig_w, top + new_h))
    return img.resize((target_width, target_height), Image.Resampling.LANCZOS)


def acquire_scene_media(
    scene: dict,
    scene_idx: int,
    project_id: str,
    project_title: str,
    assets_dir: str,
    used_urls: set,
    query_override: str = "",
    is_vertical: bool = False,
    allow_video: bool = True,
) -> tuple:
    """
    Obtém mídia cinematográfica para uma cena, sempre ligada ao tema da narrativa:
    1) Vídeo MP4 real da NASA com relevância comprovada (cenas-chave)
    2) Arte cinematográfica gerada por IA fiel à cena (quando o gerador estiver disponível)
    3) NASA Image API com relevância temática (sub-consultas progressivas)
    4) Fotografia real do Wikimedia Commons
    5) Arte cósmica procedural 1080p como fallback final
    Fotos reais são mantidas em 16:9 e exibidas pelo Ambient Canvas no 9:16 (sem cortes agressivos).
    Retorna: (kind: 'video'|'image', relative_asset_path: str, source_label: str)
    """
    img_name = f"scene_{scene_idx + 1}.jpg"
    vid_name = f"scene_{scene_idx + 1}.mp4"
    img_dest = os.path.join(assets_dir, img_name)
    vid_dest = os.path.join(assets_dir, vid_name)

    ai_w, ai_h = (1080, 1920) if is_vertical else (1920, 1080)
    query = (query_override or scene.get("visual_theme") or scene.get("headline") or project_title).strip()
    seed_int = int(hashlib.sha256(f"{project_id}_{scene_idx}_{query}".encode("utf-8")).hexdigest()[:8], 16)

    if allow_video and is_valid_video(vid_dest):
        return ("video", f"assets/{project_id}/{vid_name}", "cache-video")
    if is_valid_image(img_dest):
        return ("image", f"assets/{project_id}/{img_name}", "cache-image")

    wants_video = allow_video and (scene_idx in (0, 2, 4) or scene.get("type") == "climax")
    if wants_video and fetch_nasa_video_clip(query, vid_dest, used_urls):
        return ("video", f"assets/{project_id}/{vid_name}", "nasa-mp4")

    if _fetch_strict_nasa_image(query, img_dest, used_urls, width=1920, height=1080):
        return ("image", f"assets/{project_id}/{img_name}", "nasa-image")

    if fetch_wikimedia_image(query, img_dest, used_urls, width=1920, height=1080):
        return ("image", f"assets/{project_id}/{img_name}", "wikimedia")

    if fetch_openverse_image(query, img_dest, used_urls, width=1920, height=1080):
        return ("image", f"assets/{project_id}/{img_name}", "openverse")

    generate_cosmic_artwork(img_dest, seed_key=f"{project_id}_{img_name}_{query}")
    return ("image", f"assets/{project_id}/{img_name}", "procedural-fallback")


def _fetch_strict_nasa_image(
    query: str,
    out_path: str,
    used_urls: set,
    width: int = 1920,
    height: int = 1080,
) -> bool:
    """Busca imagem NASA relevante ao tema (sub-consultas progressivas), sem recorrer a nebulosas genéricas."""
    for q in _sub_queries(query):
        url = f"https://images-api.nasa.gov/search?q={urllib.parse.quote(q)}&media_type=image"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for item in data.get("collection", {}).get("items", [])[:15]:
                href = item.get("href")
                if not href:
                    continue
                meta = (item.get("data") or [{}])[0]
                meta_text = f"{meta.get('title', '')} {meta.get('description', '')[:400]} {' '.join(meta.get('keywords', []) or [])}"
                if _relevance(query, meta_text) < 2 or _BANNED_PHOTO_TERMS.search(meta_text):
                    continue
                try:
                    m_req = urllib.request.Request(href, headers={"User-Agent": USER_AGENT})
                    with urllib.request.urlopen(m_req, timeout=12) as m_resp:
                        assets = json.loads(m_resp.read().decode("utf-8"))
                    candidates = [a for a in assets if isinstance(a, str) and a.lower().endswith(".jpg")]
                    chosen = next((c for pref in ("~large.jpg", "~orig.jpg", "~medium.jpg") for c in candidates if pref in c and c not in used_urls), None)
                    if not chosen:
                        continue
                    dl_req = urllib.request.Request(chosen, headers={"User-Agent": USER_AGENT})
                    with urllib.request.urlopen(dl_req, timeout=25) as r:
                        img = Image.open(io.BytesIO(r.read())).convert("RGB")
                    if img.size[0] < 1000 or img.size[1] < 560:
                        continue
                    img = _center_crop_resize(img, width, height)
                    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
                    img.save(out_path, format="JPEG", quality=94)
                    if is_valid_image(out_path):
                        used_urls.add(chosen)
                        return True
                except Exception:
                    continue
        except Exception:
            continue
    return False
