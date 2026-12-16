"""
Gerador de Carrosséis Editoriais 4:5 (1080x1350) para Instagram — Scapatici Tecnologia
Produz carrosséis salváveis/compartilháveis de 7 slides de alta conversão de seguidores,
prontos para publicação assim que a conta estiver ativa.
"""

import os
import sys
import json
import textwrap
import argparse
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

PIPELINE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_DIR = os.path.dirname(PIPELINE_DIR)


def _font(size: int, bold: bool = True):
    candidates = (
        ["segoeuib.ttf", "arialbd.ttf", "impact.ttf"]
        if bold
        else ["segoeui.ttf", "arial.ttf", "calibri.ttf"]
    )
    for name in candidates:
        for folder in (r"C:\Windows\Fonts", ""):
            fp = os.path.join(folder, name) if folder else name
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _bg_canvas(bg_image_path: str | None, accent_rgb: tuple) -> Image.Image:
    w, h = 1080, 1350
    if bg_image_path and os.path.exists(bg_image_path):
        src = Image.open(bg_image_path).convert("RGB")
        sw, sh = src.size
        ratio = w / h
        if (sw / sh) > ratio:
            nw = int(sh * ratio)
            left = (sw - nw) // 2
            src = src.crop((left, 0, left + nw, sh))
        else:
            nh = int(sw / ratio)
            top = (sh - nh) // 2
            src = src.crop((0, top, sw, top + nh))
        img = src.resize((w, h), Image.Resampling.LANCZOS)
        img = ImageEnhance.Brightness(img).enhance(0.42)
        img = ImageEnhance.Contrast(img).enhance(1.18)
        img = img.convert("RGBA")
    else:
        img = Image.new("RGBA", (w, h), (7, 11, 22, 255))
        draw = ImageDraw.Draw(img)
        for y in range(h):
            t = y / h
            r = int(7 + accent_rgb[0] * 0.08 * (1 - t))
            g = int(11 + accent_rgb[1] * 0.08 * (1 - t))
            b = int(22 + accent_rgb[2] * 0.12 * (1 - t))
            draw.line([(0, y), (w, y)], fill=(r, g, b, 255))

    # Vinheta editorial limpa para máxima legibilidade
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for y in range(h):
        a = int((0.45 + 0.42 * abs((y / h) - 0.45)) * 255)
        od.line([(0, y), (w, y)], fill=(5, 8, 18, min(225, a)))
    return Image.alpha_composite(img, ov)


def _draw_wrapped(draw: ImageDraw.ImageDraw, text: str, font, x: int, y: int, max_chars: int, fill: tuple, line_gap: int = 16) -> int:
    cur_y = y
    for line in textwrap.wrap(text, width=max_chars):
        draw.text((x + 3, cur_y + 4), line, font=font, fill=(0, 0, 0, 200))
        draw.text((x, cur_y), line, font=font, fill=fill)
        bb = draw.textbbox((x, cur_y), line, font=font)
        cur_y += (bb[3] - bb[1]) + line_gap
    return cur_y


def build_carousel(slides_data: dict, out_dir: str) -> list:
    """
    Gera todos os slides 1080x1350 (4:5) de um carrossel.
    slides_data: {
      "series": "DOSSIÊ SCAPATICI",
      "cover_title": "...",
      "cover_subtitle": "...",
      "items": [{"badge": "Nº 5", "headline": "...", "body": "...", "stat": "...", "bg": None}, ...],
      "cta_title": "SALVE E SIGA @SCAPATICI.TECNOLOGIA",
      "cta_body": "..."
    }
    """
    os.makedirs(out_dir, exist_ok=True)
    accent = (0, 242, 254)
    gold = (255, 210, 0)
    white = (248, 250, 252)
    muted = (203, 213, 225)
    saved = []

    items = slides_data.get("items", [])
    total = len(items) + 2

    # Slide 1: Capa de Alto Impacto
    img = _bg_canvas(slides_data.get("cover_bg"), accent)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([80, 110, 560, 175], radius=30, fill=(8, 18, 36, 220), outline=(*accent, 220), width=3)
    d.text((112, 126), slides_data.get("series", "SCAPATICI TECNOLOGIA").upper(), font=_font(28), fill=(*accent, 255))
    next_y = _draw_wrapped(d, slides_data["cover_title"].upper(), _font(82), 80, 310, 18, (*white, 255), line_gap=22)
    _draw_wrapped(d, slides_data.get("cover_subtitle", "Deslize para descobrir →"), _font(42, bold=False), 80, next_y + 40, 32, (*gold, 255), line_gap=14)
    d.text((80, 1230), "@scapatici.tecnologia", font=_font(30, bold=False), fill=(*muted, 220))
    d.text((860, 1230), f"1 / {total}  →", font=_font(30), fill=(*accent, 255))
    p1 = os.path.join(out_dir, "slide_1.jpg")
    img.convert("RGB").save(p1, format="JPEG", quality=94)
    saved.append(p1)

    # Slides intermediários (Fatos / Mecanismos)
    for idx, item in enumerate(items, start=2):
        img = _bg_canvas(item.get("bg"), accent)
        d = ImageDraw.Draw(img)
        badge = item.get("badge", f"PONTO {idx - 1}").upper()
        d.rounded_rectangle([80, 110, 360, 178], radius=28, fill=(255, 210, 0, 235))
        d.text((115, 124), badge, font=_font(34), fill=(8, 12, 24, 255))
        y = _draw_wrapped(d, item["headline"].upper(), _font(64), 80, 250, 22, (*white, 255), line_gap=18)
        y = _draw_wrapped(d, item["body"], _font(40, bold=False), 80, y + 36, 36, (*muted, 255), line_gap=18)
        if item.get("stat"):
            stat_txt = item["stat"].upper()
            st_size = 34
            st_font = _font(st_size)
            while d.textbbox((0, 0), stat_txt, font=st_font)[2] > 840 and st_size > 22:
                st_size -= 2
                st_font = _font(st_size)
            box_top = min(y + 45, 980)
            d.rounded_rectangle([80, box_top, 1000, box_top + 110], radius=24, fill=(8, 18, 36, 230), outline=(*accent, 200), width=3)
            bb = d.textbbox((0, 0), stat_txt, font=st_font)
            d.text((115, box_top + (110 - (bb[3] - bb[1])) // 2 - 4), stat_txt, font=st_font, fill=(*accent, 255))
        d.text((80, 1230), "@scapatici.tecnologia", font=_font(30, bold=False), fill=(*muted, 220))
        d.text((860, 1230), f"{idx} / {total}  →", font=_font(30), fill=(*accent, 255))
        pi = os.path.join(out_dir, f"slide_{idx}.jpg")
        img.convert("RGB").save(pi, format="JPEG", quality=94)
        saved.append(pi)

    # Slide Final: Conversão (Salvar + Seguir + YouTube)
    img = _bg_canvas(None, gold)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([80, 220, 1000, 1060], radius=38, fill=(8, 15, 32, 240), outline=(*accent, 220), width=4)
    y = _draw_wrapped(d, slides_data.get("cta_title", "SALVE ESSE DOSSIÊ E SIGA O PERFIL!").upper(), _font(66), 130, 320, 20, (*gold, 255), line_gap=20)
    _draw_wrapped(d, slides_data.get("cta_body", "Novos episódios visuais de Ciência, Cosmos e Tecnologia toda semana. Comente qual tema você quer na Parte 2!"), _font(40, bold=False), 130, y + 40, 32, (*white, 255), line_gap=18)
    d.rounded_rectangle([130, 880, 950, 975], radius=45, fill=(*accent, 255))
    d.text((235, 906), "@SCAPATICI.TECNOLOGIA", font=_font(44), fill=(5, 10, 22, 255))
    d.text((880, 1230), f"{total} / {total}", font=_font(30), fill=(*muted, 220))
    plast = os.path.join(out_dir, f"slide_{total}.jpg")
    img.convert("RGB").save(plast, format="JPEG", quality=94)
    saved.append(plast)
    return saved


DEFAULT_LAUNCH_CAROUSEL = {
    "series": "DOSSIÊ SCAPATICI • CIÊNCIA",
    "cover_title": "5 coisas no universo que parecem mentira (mas são reais)",
    "cover_subtitle": "A nº 1 vai mudar como você enxerga o espaço. Deslize →",
    "items": [
        {
            "badge": "Nº 5",
            "headline": "Chove diamantes em Netuno e Urano",
            "body": "Sob pressões milhões de vezes maiores que a da Terra, o metano se quebra e os átomos de carbono cristalizam em diamantes que afundam como granizo.",
            "stat": "Comprovado em laboratório a laser em 2017",
        },
        {
            "badge": "Nº 4",
            "headline": "Um dia em Vênus dura mais que um ano",
            "body": "Vênus gira tão devagar — e no sentido contrário ao da Terra — que leva 243 dias terrestres para completar uma volta em si mesmo, mas só 225 dias ao redor do Sol.",
            "stat": "Dia: 243 dias  •  Ano: 225 dias",
        },
        {
            "badge": "Nº 3",
            "headline": "100 trilhões de neutrinos atravessam você agora",
            "body": "Nascidas no núcleo do Sol, essas partículas fantasmas cruzam a Terra inteira sem quase nunca tocar em um único átomo.",
            "stat": "Blindagem necessária: 1 ano-luz de chumbo",
        },
        {
            "badge": "Nº 2",
            "headline": "O núcleo da Terra é mais jovem que a superfície",
            "body": "Pela Relatividade Geral de Einstein, a gravidade mais intensa no centro do planeta faz o tempo passar frações de segundo mais devagar desde a formação da Terra.",
            "stat": "Diferença acumulada: ~2,5 anos",
        },
        {
            "badge": "Nº 1",
            "headline": "Um oceano flutuante 140 trilhões de vezes maior que os nossos",
            "body": "Ao redor do quasar APM 08279+5255 existe uma nuvem colossal de vapor d'água contendo 140 trilhões de vezes toda a água dos oceanos da Terra.",
            "stat": "Distância: ~12 bilhões de anos-luz",
        },
    ],
    "cta_title": "Salve esse post e siga @scapatici.tecnologia",
    "cta_body": "Dossiês visuais de Ciência, Cosmos e Engenharia Extrema toda semana. Comente qual desses 5 mais te surpreendeu!",
}


def main():
    ap = argparse.ArgumentParser(description="Gerador de Carrosséis 4:5 (1080x1350) para Instagram")
    ap.add_argument("--out-dir", default=os.path.join(PROJECT_DIR, "projects", "carousel-001-5-fatos-universo"), help="Pasta de saída dos slides")
    ap.add_argument("--json", help="Arquivo JSON opcional com a estrutura do carrossel")
    args = ap.parse_args()
    data = json.load(open(args.json, encoding="utf-8")) if args.json else DEFAULT_LAUNCH_CAROUSEL
    files = build_carousel(data, args.out_dir)
    print(f"[CARROSSEL] ✅ {len(files)} slides 1080x1350 gerados em: {args.out_dir}")


if __name__ == "__main__":
    main()
