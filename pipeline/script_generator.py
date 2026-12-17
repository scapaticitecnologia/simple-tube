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


_ENTITY_IGNORE = {
    "como", "para", "sobre", "entre", "onde", "quando", "porque", "misterio", "enigma",
    "universo", "espaco", "cosmos", "ciencia", "terra", "mundo", "historia", "maior",
    "menor", "mais", "novo", "nova", "grande", "poder", "forca", "estranho", "impossivel",
    "descoberta", "teoria", "fisica", "astronomia", "tecnologia", "planeta", "estrela",
    "planetas", "estrelas", "oceano", "oceanos", "sistema", "energia", "gravidade",
    "buraco", "buracos", "negro", "negros", "foguete", "nucleo", "galaxia", "galaxias",
    "particula", "particulas", "materia", "radiacao", "atmosfera", "superficie",
    "velocidade", "temperatura", "telescopio", "cientistas", "humanidade", "natureza",
    "segredo", "incrivel", "poderoso", "perigoso", "extremo", "extrema", "objeto",
    "objetos", "espacial", "cosmico", "cosmica", "futuro", "tempo", "sonda", "sondas",
    "missao", "nave", "naves", "fenomeno", "efeito", "estudo", "realidade", "verdade",
}


def _entity_tokens(text: str) -> set:
    parts = re.split(r"[-_\s]+", slugify(text, 120))
    return {p for p in parts if len(p) >= 5 and p not in _ENTITY_IGNORE}


def _blocked_hit(slug: str, blocked_slugs, blocked_titles=None, extra_text: str = "") -> bool:
    for b in (blocked_slugs or ()):
        if slug == b or (b and (b in slug or slug in b) and min(len(b), len(slug)) >= 12):
            return True
    candidate_ents = _entity_tokens(f"{slug} {extra_text}")
    if not candidate_ents:
        return False
    for b in (blocked_slugs or ()):
        b_ents = _entity_tokens(str(b))
        overlap = candidate_ents & b_ents
        if len(overlap) >= 2:
            return True
    if blocked_titles:
        for t in blocked_titles[-120:]:
            t_ents = _entity_tokens(t)
            overlap = candidate_ents & t_ents
            if len(overlap) >= 2:
                return True
    return False


def _str_list(v, n=None):
    return isinstance(v, list) and all(isinstance(x, str) and x.strip() for x in v) and (n is None or len(v) == n)


# ---------------------------------------------------------------- curtos (TikTok/Shorts)
SHORT_PROMPT = """Você é roteirista sênior de retenção viral do canal Scapatici Tecnologia (Ciência, Cosmos e Engenharia Extrema).
Crie UM episódio curto ORIGINAL em português do Brasil no formato TikTok Creator Rewards / YouTube Shorts (>1 minuto).
Responda SOMENTE um objeto JSON com as chaves:
title, headline, description, narration, tags (6 a 8 strings minúsculas sem acento, a primeira "scapaticitecnologia"),
chapters (EXATAMENTE 6 itens: {{"headline": "N. TEXTO EM CAIXA ALTA", "stats": {{"label": "...", "value": "..."}}, "image_query": "..."}}).

REGRAS DE RETENÇÃO E QUALIDADE:
- Escolha um dos 3 pilares: "E Se..." (cenário extremo), "Dossiê do Impossível" (anomalia real) ou "Engenharia Extrema" (tecnologia de fronteira).
- title: título curto de alto CTR para público amplo (evite jargão acadêmico na primeira palavra).
- narration: entre 235 e 280 palavras, em um único parágrafo, ritmo cinematográfico.
- GANCHO NOS 3 PRIMEIROS SEGUNDOS: abra direto com um contraste chocante, número concreto ou ameaça/curiosidade visual. NUNCA comece com "Novas notícias científicas" nem introdução escolar.
- Antes da frase final obrigatória, inclua UMA pergunta direta ou provocação binária para gerar comentários.
- A narração termina EXATAMENTE com: "{cta}"
- Números por extenso na narração (ex.: "dois mil e vinte", "quinhentos anos-luz").
- Sem termos em inglês (exceto nomes próprios e siglas).
- Fatos verificáveis e conservadores; NÃO invente números, datas ou estudos.
- image_query: EXATAMENTE 2 a 4 palavras-chave CONCRETAS em INGLÊS para busca real de fotografia científica na NASA/Wikimedia (ex.: "Boomerang Nebula Hubble", "ALMA radio telescope", "CERN LHC tunnel", "solar eclipse corona"). PROIBIDO frases longas ou adjetivos de IA como "realistic render", "closeup", "futuristic", "illustration", "glowing", "dark void". Cada um dos 6 capítulos deve buscar um objeto real diferente que exemplifique exatamente o que está sendo narrado naquela parte.
- headline: caixa alta, até 38 caracteres. description: 1 a 2 frases.
- Tema 100% inédito. NÃO repita nem use o mesmo objeto/tema destes já publicados:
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
    # Garante fechamento oficial Scapatici Tecnologia sem descartar bons roteiros por 1 caractere de pontuação
    if not narr.endswith(CTA_FINAL):
        if "scapatici tecnologia" in narr[-110:].lower():
            narr = re.sub(r"[^.!?]*scapatici tecnologia[^.!?]*[.!?]?$", CTA_FINAL, narr, flags=re.I).strip()
        else:
            narr = narr.rstrip(" .!?") + ". " + CTA_FINAL
    nw = len(_words(narr))
    if nw < 180 or nw > 380:
        _log(f"descartado: contagem de palavras fora do intervalo ({nw})")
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
            extra_sig = f"{item['title']} {' '.join(item.get('tags', []))} {item['narration'][:220]}"
            if _blocked_hit(slug, blocked_slugs, titles, extra_text=extra_sig):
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


# ---------------------------------------------------------------- longos (YouTube 7-8 min)
LONG_PROMPT = """Você é diretor de documentários e estrategista de YouTube do canal Scapatici Tecnologia (Ciência, Cosmos e Engenharia Extrema).
Crie UM blueprint de vídeo longo ORIGINAL de 7 a 8 minutos em português do Brasil (otimizado para alto CTR e Watch Time rumo à monetização YPP).
Responda SOMENTE um objeto JSON com as chaves:
slug (ascii-kebab inédito), keywords (5 a 8 strings em inglês), title, alt_titles (EXATAMENTE 2), topic, summary, tags (6 a 8; a primeira "scapatici tecnologia"),
thumbnail_text {{line1, line2, subtitle}} (caixa alta; line1 e line2 com NO MÁXIMO 2 a 3 palavras impactantes cada!), thumb_query (inglês, 1 assunto central épico), cta_headline (caixa alta), cta_question (pergunta de debate para comentários),
shorts_narration (1 a 2 frases de gancho terminando EXATAMENTE com: "{cta}"),
queries (EXATAMENTE 7 buscas curtas de 2 a 4 palavras-chave CONCRETAS em INGLÊS para fotos reais NASA/Wikimedia, sem palavras de IA como "render/illustration/futuristic", 100% sincronizadas com cada um dos 7 atos),
acts (EXATAMENTE 7 itens: key, type, headline (caixa alta), highlights (EXATAMENTE 3, caixa alta), stat_label, stat_value, narration).

REGRAS DE RETENÇÃO E STORYTELLING:
- Escolha um dos 3 pilares de alto CTR: "E Se..." (cenário extremo), "Dossiê do Impossível" (anomalia cósmica/física) ou "Engenharia Extrema" (tecnologia de fronteira).
- title: título magnético de curiosidade imediata (NUNCA comece com jargão acadêmico obscuro).
- type de cada ato: um de hook, investigation, revelation, climax. O primeiro é hook e o último climax.
- narration de cada ato: entre 135 e 195 palavras (soma total entre 980 e 1.350 palavras para render 7 a 8 minutos de documentário profundo!).
- Cada ato deve terminar com um gancho de transição que puxe o espectador para o ato seguinte (open loop).
- Números por extenso na narração. Sem termos em inglês (exceto nomes próprios e siglas).
- Fatos verificáveis e conservadores; NÃO invente números, estudos ou citações.
- Tema 100% inédito. NÃO use estes slugs já usados:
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
            if w < 105 or w > 235:
                return None
            total += w
        if total < 840:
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
