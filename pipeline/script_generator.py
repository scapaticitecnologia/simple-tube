# -*- coding: utf-8 -*-
"""
Gerador de roteiros originais (divulgação científica pt-BR) via API REST do Gemini.
Usa apenas urllib (sem SDK). Sem chave configurada, degrada com elegância: retorna [].
"""
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime

PIPELINE_DIR = os.path.dirname(os.path.abspath(__file__))
KEY_FILE = os.path.join(PIPELINE_DIR, "publishing", "gemini_api_key.txt")
API_BASE = "https://generativelanguage.googleapis.com/v1beta"
FALLBACK_MODEL = "gemini-2.5-flash"
FALLBACK_MODELS = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.5-flash", "gemini-flash-lite-latest"]
CTA_FINAL = "Siga o perfil, inscreva-se no canal Scapatici Tecnologia e até o próximo vídeo!"

_MODEL_CACHE = {}


def _log(msg: str):
    print(f"[script_generator] {msg}", flush=True)


# ---------------------------------------------------------------- chave / modelo
def get_api_key():
    """Lê GEMINI_API_KEY do ambiente; senão do arquivo publishing/gemini_api_key.txt."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if key:
        return key
    try:
        if os.path.exists(KEY_FILE):
            with open(KEY_FILE, "r", encoding="utf-8") as f:
                key = f.read().strip()
            if key:
                return key
    except Exception as e:
        _log(f"falha ao ler arquivo de chave: {type(e).__name__}")
    return None


def _http(url: str, data=None, timeout=90):
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def pick_model(key: str) -> str:
    """Escolhe um modelo 'flash' de texto estável com generateContent. Cache em memória."""
    if "model" in _MODEL_CACHE:
        return _MODEL_CACHE["model"]
    chosen = FALLBACK_MODEL
    try:
        data = _http(f"{API_BASE}/models?key={key}", timeout=30)
        flash = []
        for m in data.get("models", []):
            name = str(m.get("name", "")).replace("models/", "")
            if "flash" in name and "generateContent" in m.get("supportedGenerationMethods", []):
                if any(x in name for x in ("tts", "image", "omni")):
                    continue
                flash.append(name)
        preferred = [n for n in FALLBACK_MODELS if n in flash]
        clean = [n for n in flash if not any(x in n for x in ("lite", "preview", "exp", "latest"))]
        if preferred:
            chosen = preferred[0]
        elif clean:
            chosen = clean[0]
        elif flash:
            chosen = flash[0]
        _MODEL_CACHE["candidates"] = list(dict.fromkeys([chosen] + preferred + clean + flash))[:4]
    except Exception as e:
        _log(f"não foi possível listar modelos ({type(e).__name__}); usando {FALLBACK_MODEL}")
        _MODEL_CACHE["candidates"] = list(FALLBACK_MODELS)
    _MODEL_CACHE["model"] = chosen
    return chosen


def _parse_json_text(text: str):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    return json.loads(t)


def _call_gemini(prompt: str, key: str, model: str, temperature: float = 0.9) -> dict:
    """POST generateContent com JSON forçado; tenta fallback de modelo em 429/500/503."""
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": temperature},
    }).encode("utf-8")
    models_to_try = list(dict.fromkeys([model] + _MODEL_CACHE.get("candidates", FALLBACK_MODELS)))
    last = None
    for cur_model in models_to_try:
        url = f"{API_BASE}/models/{cur_model}:generateContent?key={key}"
        for attempt in range(2):
            try:
                data = _http(url, body)
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return _parse_json_text(text)
            except urllib.error.HTTPError as e:
                last = f"{cur_model}: HTTP {e.code}"
                if e.code in (429, 500, 503):
                    if attempt == 0:
                        time.sleep(2)
                        continue
                    break  # tenta próximo modelo de fallback
                break
            except (KeyError, IndexError, ValueError) as e:
                last = f"{cur_model}: resposta inválida ({type(e).__name__})"
                if attempt == 0:
                    time.sleep(1)
                    continue
                break
            except Exception as e:
                last = f"{cur_model}: {type(e).__name__}"
                if attempt == 0:
                    time.sleep(2)
                    continue
                break
    raise RuntimeError(f"Gemini falhou: {last}")  # nunca inclui a chave


# ---------------------------------------------------------------- utilidades
def slugify(text: str, maxlen: int = 40) -> str:
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:maxlen].strip("-")


def _words(text: str) -> list:
    return re.findall(r"[A-Za-zÀ-ÿ']+", str(text))


def _import_validator():
    if PIPELINE_DIR not in sys.path:
        sys.path.insert(0, PIPELINE_DIR)
    try:
        from trend_replenisher import is_professional_ptbr_content
        return is_professional_ptbr_content
    except Exception:
        return None


def _minimal_validate(item: dict):
    """Validação mínima própria (usada se trend_replenisher não puder ser importado)."""
    narr = str(item.get("narration") or item.get("shorts_narration") or "")
    if len(_words(narr)) < 180:
        return False, "narração curta"
    en = {"the", "and", "of", "is", "with", "this", "that", "for", "are", "was"}
    hits = sum(1 for w in _words(narr) if w.lower() in en)
    if hits / max(len(_words(narr)), 1) > 0.02:
        return False, "excesso de inglês"
    if item.get("chapters") is not None and len(item["chapters"]) < 6:
        return False, "menos de 6 capítulos"
    return True, "ok"


def _validate(item: dict):
    fn = _import_validator()
    if fn is None:
        return _minimal_validate(item)
    try:
        ok, why = fn(item)
        return bool(ok), why
    except Exception:
        return _minimal_validate(item)


def _blocked_hit(slug: str, blocked_slugs) -> bool:
    return any(slug == b or (b and (b in slug or slug in b) and min(len(b), len(slug)) >= 12)
               for b in (blocked_slugs or ()))


def _str_list(v, n=None):
    return isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v) and (n is None or len(v) == n)


# ---------------------------------------------------------------- curtos (TikTok/Shorts)
SHORT_PROMPT = """Você é roteirista sênior de divulgação científica do canal Scapatici Tecnologia.
Crie UM episódio curto ORIGINAL em português do Brasil. Responda SOMENTE um objeto JSON com as chaves:
title, headline, description, narration, tags (6 a 8 strings minúsculas sem acento, a primeira "scapaticitecnologia"),
chapters (EXATAMENTE 6 itens: {{"headline": "N. TEXTO EM CAIXA ALTA", "stats": {{"label": "...", "value": "..."}}, "image_query": "..."}}).

REGRAS:
- narration: entre 235 e 285 palavras, em um único parágrafo, tom de documentário.
- Gancho forte nas 2 primeiras frases (curiosidade ou dado surpreendente). NUNCA comece com "Novas notícias científicas".
- Números por extenso na narração (ex.: "dois mil e vinte", "quinhentos anos-luz").
- Sem termos em inglês (exceto nomes próprios e siglas).
- Fatos verificáveis e conservadores; NÃO invente números, datas ou estudos. Use "cerca de" quando houver incerteza.
- A narração termina EXATAMENTE com: "{cta}"
- image_query: em INGLÊS, descritivo, específico e fotografável (ex.: "red supergiant star glowing in orion constellation night sky").
- headline: caixa alta, até 40 caracteres. description: 1 a 2 frases.
- Tema inédito. NÃO repita nem se aproxime destes temas já usados:
{blocked}
{extra}"""


def _build_short_item(raw: dict):
    if not isinstance(raw, dict):
        return None
    title = str(raw.get("title", "")).strip()
    narr = str(raw.get("narration", "")).strip()
    chapters = raw.get("chapters")
    tags = raw.get("tags")
    if not title or not narr or not isinstance(chapters, list) or len(chapters) != 6:
        return None
    if not _str_list(tags):
        return None
    for ch in chapters:
        st = ch.get("stats") if isinstance(ch, dict) else None
        if not (isinstance(st, dict) and st.get("label") and st.get("value")
                and ch.get("headline") and ch.get("image_query")):
            return None
    if not narr.endswith(CTA_FINAL):
        return None
    nw = len(_words(narr))
    if nw < 220 or nw > 300:
        return None
    slug = slugify(title)
    if not slug:
        return None
    return {
        "id": f"tiktok-gen-{datetime.now().strftime('%Y%m%d')}-{slug}",
        "title": title,
        "headline": str(raw.get("headline", title)).strip().upper(),
        "description": str(raw.get("description", "")).strip(),
        "narration": narr,
        "tags": [str(t) for t in tags],
        "chapters": [{
            "headline": str(c["headline"]).strip(),
            "stats": {"label": str(c["stats"]["label"]), "value": str(c["stats"]["value"])},
            "image_query": str(c["image_query"]).strip(),
        } for c in chapters],
    }


def generate_short_episodes(n: int, blocked_slugs: set, blocked_titles: list) -> list:
    """Gera até n episódios curtos (1 por chamada, até 3 rodadas por vaga). [] sem chave."""
    key = get_api_key()
    if not key:
        _log("GEMINI_API_KEY ausente: nenhum roteiro gerado.")
        return []
    model = pick_model(key)
    blocked_slugs = set(blocked_slugs or ())
    titles = list(blocked_titles or [])
    results = []
    for _ in range(max(0, n)):
        accepted = None
        for rodada in range(1, 4):
            blocked_txt = "\n".join(f"- {t}" for t in titles[-80:]) or "- (nenhum)"
            extra = "" if rodada == 1 else "\nATENÇÃO: tentativa anterior reprovada. Respeite a contagem de palavras, escreva 100% em português e não repita tema."
            prompt = SHORT_PROMPT.format(cta=CTA_FINAL, blocked=blocked_txt, extra=extra)
            try:
                raw = _call_gemini(prompt, key, model, 0.9)
            except Exception as e:
                _log(f"rodada {rodada}: {e}")
                continue
            if isinstance(raw, list) and raw:
                raw = raw[0]
            item = _build_short_item(raw)
            if not item:
                _log(f"rodada {rodada}: estrutura inválida")
                continue
            slug = item["id"].split("-", 3)[-1]
            if _blocked_hit(slug, blocked_slugs):
                _log(f"rodada {rodada}: tema bloqueado ({slug})")
                continue
            ok, why = _validate(item)
            if not ok:
                _log(f"rodada {rodada}: reprovado ({why})")
                continue
            accepted = item
            break
        if accepted:
            results.append(accepted)
            blocked_slugs.add(accepted["id"].split("-", 3)[-1])
            titles.append(accepted["title"])
    return results


# ---------------------------------------------------------------- longos (YouTube)
LONG_PROMPT = """Você é roteirista sênior de documentários de divulgação científica do canal Scapatici Tecnologia.
Crie UM blueprint de vídeo longo ORIGINAL em português do Brasil. Responda SOMENTE um objeto JSON com as chaves:
slug (ascii-kebab inédito), keywords (5 a 8 strings em inglês), title, alt_titles (EXATAMENTE 2), topic, summary, tags (6 a 8; a primeira "scapatici tecnologia"),
thumbnail_text {{line1, line2, subtitle}} (caixa alta, linhas curtas), thumb_query (inglês), cta_headline (caixa alta), cta_question,
shorts_narration (1 a 2 frases de gancho terminando EXATAMENTE com: "{cta}"),
queries (EXATAMENTE 7 buscas de imagem em INGLÊS, específicas e fotografáveis),
acts (EXATAMENTE 7 itens: key, type, headline (caixa alta), highlights (EXATAMENTE 3, caixa alta), stat_label, stat_value, narration).

REGRAS:
- type de cada ato: um de hook, investigation, revelation, climax. O primeiro é hook e o último climax.
- narration de cada ato: 55 a 90 palavras; soma de todos os atos de pelo menos 480 palavras.
- Números por extenso na narração. Sem termos em inglês (exceto nomes próprios e siglas).
- Fatos verificáveis e conservadores; NÃO invente números, estudos ou citações. Gancho forte no primeiro ato.
- Tom de documentário. Tema inédito: NÃO use estes slugs já usados:
{blocked}
{extra}"""

ACT_TYPES = {"hook", "investigation", "revelation", "climax"}


def _build_long_item(raw: dict):
    if not isinstance(raw, dict):
        return None
    try:
        slug = slugify(raw.get("slug") or raw.get("title", ""), 60)
        acts = raw["acts"]
        if not slug or not isinstance(acts, list) or len(acts) != 7:
            return None
        if not (_str_list(raw["alt_titles"], 2) and _str_list(raw["queries"], 7) and _str_list(raw["tags"])
                and _str_list(raw["keywords"])):
            return None
        th = raw["thumbnail_text"]
        for k in ("line1", "line2", "subtitle"):
            if not str(th.get(k, "")).strip():
                return None
        for k in ("title", "topic", "summary", "thumb_query", "cta_headline", "cta_question", "shorts_narration"):
            if not str(raw.get(k, "")).strip():
                return None
        total = 0
        for a in acts:
            if a.get("type") not in ACT_TYPES or not _str_list(a.get("highlights"), 3):
                return None
            if not (a.get("key") and a.get("headline") and a.get("stat_label") and a.get("stat_value")):
                return None
            w = len(_words(a.get("narration", "")))
            if w < 50 or w > 95:
                return None
            total += w
        if total < 480:
            return None
    except (KeyError, AttributeError, TypeError):
        return None
    item = {k: raw[k] for k in ("keywords", "title", "alt_titles", "topic", "summary", "tags",
                                 "thumbnail_text", "thumb_query", "cta_headline", "cta_question",
                                 "shorts_narration", "queries")}
    item = {"slug": slug, **item}
    item["acts"] = [{k: a[k] for k in ("key", "type", "headline", "highlights", "stat_label",
                                        "stat_value", "narration")} for a in acts]
    return item


def generate_long_blueprints(n: int, blocked_slugs: set) -> list:
    """Gera até n blueprints longos compatíveis com DEEP_TREND_BANK. [] sem chave."""
    key = get_api_key()
    if not key:
        _log("GEMINI_API_KEY ausente: nenhum blueprint gerado.")
        return []
    model = pick_model(key)
    blocked = set(blocked_slugs or ())
    results = []
    for _ in range(max(0, n)):
        for rodada in range(1, 4):
            blocked_txt = "\n".join(f"- {s}" for s in sorted(blocked)[-100:]) or "- (nenhum)"
            extra = "" if rodada == 1 else "\nATENÇÃO: tentativa anterior reprovada. Respeite 7 atos, 55-90 palavras por ato e 100% português."
            try:
                raw = _call_gemini(LONG_PROMPT.format(cta=CTA_FINAL, blocked=blocked_txt, extra=extra),
                                   key, model, 0.9)
            except Exception as e:
                _log(f"rodada {rodada}: {e}")
                continue
            if isinstance(raw, list) and raw:
                raw = raw[0]
            bp = _build_long_item(raw)
            if not bp:
                _log(f"rodada {rodada}: estrutura inválida")
                continue
            if _blocked_hit(bp["slug"], blocked):
                _log(f"rodada {rodada}: slug bloqueado ({bp['slug']})")
                continue
            narr = " ".join(a["narration"] for a in bp["acts"])
            ok, why = _validate({"title": bp["title"], "description": bp["summary"], "narration": narr})
            if not ok:
                _log(f"rodada {rodada}: reprovado ({why})")
                continue
            results.append(bp)
            blocked.add(bp["slug"])
            break
    return results


# ---------------------------------------------------------------- CLI
def main(argv):
    if "--check" in argv:
        key = get_api_key()
        if not key:
            print("Chave Gemini: AUSENTE (defina GEMINI_API_KEY ou pipeline/publishing/gemini_api_key.txt)")
            return 1
        print("Chave Gemini: presente")
        print(f"Modelo escolhido: {pick_model(key)}")
        return 0
    if "--demo-short" in argv:
        eps = generate_short_episodes(1, set(), [])
        if not eps:
            print("Nenhum episódio gerado.")
            return 1
        print(f"{eps[0]['title']} — {len(_words(eps[0]['narration']))} palavras")
        return 0
    print("Uso: python pipeline/script_generator.py --check | --demo-short")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
