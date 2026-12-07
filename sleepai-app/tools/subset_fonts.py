"""앱에 묶는 글꼴을 쓰는 글자만 남겨 woff2로 만든다 (APP_UI_REDESIGN_PLAN 2장, 결정 7-8).

앱은 인터넷 없이 보드만 있는 Wi-Fi에서도 열려야 해서 글꼴 파일을 앱 안에 둔다.
- IBM Plex Sans KR 400·500·600: 기본 라틴 + 한글 KS X 1001 완성형 2,350자 + 앱에서 쓰는 기호.
  보드 이름 등 이 범위 밖의 글자는 시스템 글꼴로 대신 그린다.
- Fraunces(가변): 숫자·시각에만 쓰므로 기본 라틴과 기호만. WONK 축은 0으로 고정하고 opsz·wght·SOFT는 남긴다.

준비: pip install fonttools brotli
원본 TTF는 google/fonts 저장소(ofl/fraunces, ofl/ibmplexsanskr)에서 받는다.
실행: python subset_fonts.py <원본 TTF 폴더> <출력 폴더(app/public/fonts)>
"""
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

SYMBOLS = "–—·…‘’“”→←×‖−°●○※％～"


def ksx1001_hangul() -> str:
    out = []
    for cp in range(0xAC00, 0xD7A4):
        ch = chr(cp)
        try:
            ch.encode("euc-kr")
            out.append(ch)
        except UnicodeEncodeError:
            pass
    return "".join(out)


def latin() -> str:
    return "".join(chr(c) for c in range(0x20, 0x7F))


def write_subset(font: TTFont, text: str, out: Path) -> None:
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    sub.populate(text=text)
    sub.subset(font)
    font.flavor = "woff2"
    font.save(out)
    print(f"{out.name}: {out.stat().st_size // 1024} KB")


def main(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    kr_text = latin() + SYMBOLS + ksx1001_hangul()
    for weight, name in [(400, "Regular"), (500, "Medium"), (600, "SemiBold")]:
        f = TTFont(next(src.glob(f"*IBMPlexSansKR-{name}.ttf")))
        write_subset(f, kr_text, dst / f"IBMPlexSansKR-{weight}.woff2")

    fr = TTFont(next(src.glob("*Fraunces*.ttf")))
    fr = instancer.instantiateVariableFont(fr, {"WONK": 0})
    write_subset(fr, latin() + SYMBOLS, dst / "Fraunces-var.woff2")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(Path(sys.argv[1]), Path(sys.argv[2]))
