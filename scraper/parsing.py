"""Pure functions: classify a product and read its pack size. No network access here."""
import re
import unicodedata

WHEY, CREATINE, MAGNESIUM = "whey", "creatine", "magnesium"


def fold(text):
    """Lowercase and strip accents, so Vietnamese titles match plain ASCII patterns."""
    text = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def classify(title):
    """Return (category, subtype) or None when the product is not one we track."""
    t = fold(title)
    if re.search(r"^sample\b|\b(bar|cookie|wafer)\b", t):  # single servings and snacks
        return None
    if re.search(r"magnes|magie", t):
        # "bis-glycinate", "bisglycinate" and "glycinate" are the same thing to the buyer.
        return (MAGNESIUM, "glycinate") if "glycinate" in t else None
    if "creatine" in t and not re.search(r"whey|pre-?workout|mass", t):
        return CREATINE, "creatine"
    if re.search(r"\b(blend|concentrate|mass gainer|casein)\b", t):
        return None
    if re.search(r"hydro(?!xy)", t) and re.search(r"whey|iso|protein", t):
        return WHEY, "hydrolyzed"
    # Brand names often glue it: "Isomorph", "IsoJect", "ISO Gold".
    if re.search(r"\biso|isolate", t):
        return WHEY, "isolate"
    return None


NUM = r"(\d+(?:[.,]\d+)?)"


def _number(text):
    return float(text.replace(",", "."))


def pack_size(*texts, min_grams=100):
    """Read the pack size from the most specific text first (size option, then title).

    Returns {"kind": "kg" | "caps" | "serv", "value": number} or None.
    """
    for text in texts:
        t = fold(text)
        if not t:
            continue
        m = re.search(rf"{NUM}\s*(?:\w+\s+)?(?:capsules?|caps|tablets?|tabs|softgels?|vien)\b", t)
        if m and _number(m[1]) >= 10:
            return {"kind": "caps", "value": int(_number(m[1]))}
        m = re.search(rf"{NUM}\s*(?:kg|kgs|kilo\w*)\b", t)
        if m:
            return {"kind": "kg", "value": round(_number(m[1]), 3)}
        for m in re.finditer(rf"{NUM}\s*(?:grams?|gams?|gr|g)\b", t):
            if _number(m[1]) >= min_grams:  # "5g creatine" is a dose, not a pack
                return {"kind": "kg", "value": round(_number(m[1]) / 1000, 3)}
        m = re.search(rf"{NUM}\s*(?:lbs?|pounds?)\b", t)
        if m:
            return {"kind": "kg", "value": round(_number(m[1]) * 0.45359237, 3)}
        m = re.search(rf"{NUM}\s*(?:servings?|lan dung)\b", t)
        if m:
            return {"kind": "serv", "value": int(_number(m[1]))}
    return None


def is_size_option(name):
    """True for option names such as "Size", "Kích thước", "Khối lượng"."""
    return bool(re.search(r"size|kich thuoc|khoi luong|trong luong|quy cach|dung tich|weight", fold(name)))
