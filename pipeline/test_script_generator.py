# -*- coding: utf-8 -*-
"""Testes offline do script_generator (monkeypatch manual de _call_gemini)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import script_generator as sg

BASE = ("A luz de uma estrela distante viaja pelo espaço durante milhares de anos antes de chegar até os nossos olhos "
        "e carrega informações preciosas sobre a composição e a história do astro que a emitiu ")


def narracao(palavras=255):
    texto = (BASE * 30).split()[: palavras - len(sg.CTA_FINAL.split())]
    return " ".join(texto) + " " + sg.CTA_FINAL


def item(titulo="Estrelas que viajam no tempo", narr=None):
    return {
        "title": titulo, "headline": "LUZ DO PASSADO", "description": "Descrição curta.",
        "narration": narr or narracao(),
        "tags": ["scapaticitecnologia", "estrelas", "ciencia", "astronomia", "luz", "universo"],
        "chapters": [{"headline": f"{i}. CAPÍTULO", "stats": {"label": "L", "value": "V"},
                      "image_query": "distant star field night sky long exposure"} for i in range(1, 7)],
    }


def com_fake(respostas, chave="chave-falsa"):
    fila = list(respostas)
    sg.get_api_key = lambda: chave
    sg.pick_model = lambda k: "gemini-fake"
    sg._call_gemini = lambda prompt, key, model, temperature=0.9: fila.pop(0)
    return fila


def main():
    # (a) sem chave -> []
    os.environ.pop("GEMINI_API_KEY", None)
    sg.get_api_key = lambda: None
    assert sg.generate_short_episodes(1, set(), []) == []
    assert sg.generate_long_blueprints(1, set()) == []
    print("OK (a) sem chave retorna []")

    # (b) item válido passa e segue o esquema
    com_fake([item()])
    r = sg.generate_short_episodes(1, set(), [])
    assert len(r) == 1, r
    assert r[0]["id"].startswith("tiktok-gen-") and len(r[0]["chapters"]) == 6
    assert set(r[0]) == {"id", "title", "headline", "description", "narration", "tags", "chapters"}
    print("OK (b) item válido aceito:", r[0]["id"])

    # (c) inglês excessivo / curto rejeitado; segunda rodada usada
    ingles = ("the star is very bright and the light of this star is with the universe and that is for all ") * 20
    ruim = item("Tema ruim em ingles", narr=" ".join(ingles.split()[:250]) + " " + sg.CTA_FINAL)
    curto = item("Tema curto", narr="Frase curta demais. " + sg.CTA_FINAL)
    fila = com_fake([ruim, curto, item("Segunda rodada boa")])
    r = sg.generate_short_episodes(1, set(), [])
    assert len(r) == 1 and r[0]["title"] == "Segunda rodada boa" and not fila, (r, fila)
    print("OK (c) reprovados descartados, segunda/terceira rodada usada")

    # (d) slug bloqueado descartado
    com_fake([item("Tema repetido de teste")] * 3)
    r = sg.generate_short_episodes(1, {"tema-repetido-de-teste"}, [])
    assert r == [], r
    print("OK (d) slug bloqueado descartado")
    print("TODOS OS TESTES PASSARAM")


if __name__ == "__main__":
    main()

