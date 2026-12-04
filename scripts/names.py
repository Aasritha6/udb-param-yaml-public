"""Parameter-name helpers shared by the sync, history and score scripts.

canon_name(): the sheet may spell HPM_COUNTER03_WIDTH (zero-padded so the family sorts) while UDB's real file is HPM_COUNTER3_WIDTH.
Both are the same parameter, so comparisons use the canonical form (leading zeros of a number removed). Only digits right after a letter or
underscore are touched: HPM_COUNTER10_WIDTH and MSTATEEN0_SE0_TYPE stay as they are."""
import re

_PAD = re.compile(r"(?<=[A-Za-z_])0+(?=\d)")


def canon_name(name):
    return _PAD.sub("", str(name).strip())


def padded_spellings(all_names, min_members=3):
    """{real name: zero-padded spelling} for numbered families whose members have different digit counts
    (HPM_COUNTER3_WIDTH .. HPM_COUNTER31_WIDTH -> HPM_COUNTER03_WIDTH .. HPM_COUNTER31_WIDTH), so that the family sorts. Single-width families are left alone."""
    fam = {}
    for n in all_names:
        m = re.fullmatch(r"(.*?[A-Za-z_])(\d+)(_.*|)", n)
        if m:
            fam.setdefault((m.group(1), m.group(3)), []).append((n, m.group(2)))
    out = {}
    for (pre, suf), members in fam.items():
        width = max(len(d) for _, d in members)
        if len(members) >= min_members and len({len(d) for _, d in members}) > 1:
            for n, d in members:
                if len(d) < width:
                    out[n] = f"{pre}{d.zfill(width)}{suf}"
    return out
