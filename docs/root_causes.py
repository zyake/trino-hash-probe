"""Build the three figures in ROOT_CAUSES.md from the archived lookup tests."""
import csv
from html import escape
from pathlib import Path
import sys

DOCS = Path(__file__).resolve().parent
DATA = DOCS.parent / "results/lookup"
INK, GRAY, LINE = "#142e45", "#415a70", "#bbcbd7"
TEAL, NAVY, AMBER = "#006b60", "#284f98", "#9e480d"
LIGHT, BLUE, SAND = "#dcf3ec", "#e5edff", "#fff0df"


def data(file):
    with (DATA / file).open() as f:
        return list(csv.DictReader(f))


def box(x, y, w, h, fill, r=8):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}"/>'


def label(x, y, text, size=17, color=INK, weight=400, align="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{align}">{escape(text)}</text>')


def link(x, y, end):
    return (f'<path d="M{x} {y} H{end} m-6 -5 l6 5 -6 5" stroke="{GRAY}" '
            'fill="none" stroke-width="2"/>')


def figure(name, height, title, description, parts):
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {height}" '
        'font-family="system-ui, sans-serif" role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>',
        box(0, 0, 960, height, "#f6f8fb", 12), label(26, 38, title, 23, INK, 700),
        *parts, '</svg>'
    ]
    path = DOCS / f"{name}.svg"
    text = "\n".join(lines) + "\n"
    if "--check" in sys.argv:
        if text != path.read_text():
            raise ValueError(f"Regenerate {path.name} using python3 docs/root_causes.py")
    else:
        path.write_text(text)


def chain():
    parts = [label(26, 68, "Illustrative hit for customer 42. Each arrow carries information needed to locate the next value.", 17, GRAY)]
    for i, (head, value, detail) in enumerate([
        ("Control bytes", "Slot s", "Fingerprint match"),
        ("Slot to ID", "ID 2,051", "groupIdsByHash[s]"),
        ("Record block", "Block 2", "2,051 ÷ 1,024, floored"),
        ("Stored key", "42 = 42", "Record starts at byte 15")
    ]):
        x = 25 + 235*i
        parts.extend([box(x, 95, 205, 116, LIGHT if i == 3 else BLUE),
                      label(x+102.5, 123, head, 17, GRAY, 500, "middle"),
                      label(x+102.5, 162, value, 24, TEAL if i == 3 else NAVY, 700, "middle"),
                      label(x+102.5, 191, detail, 15, INK, 400, "middle")])
        if i < 3:
            parts.append(link(x+210, 153, x+229))
    r = next(row for row in data("trace-summary.csv") if row["token"] == "100" and row["stage"] == "all")
    hits = int(r["hits"])
    parts += [label(26, 252, "Measured in one grouped query", 17, INK, 650),
              label(26, 283, f'{hits:,} existing groups found', 18, TEAL, 650),
              label(390, 283, f'{100*int(r["firstHits"])/hits:.2f}% of hits resolved in the first eight slots', 18, TEAL, 650)]
    figure("lookup-chain", 307, "One fingerprint match still leads to a full key check",
           "A slot yields a group ID. The ID selects a record block and an offset for the stored key.", parts)


def locality():
    rows = data("locality-summary.csv")
    values = {(int(r["groups"]),r["order"],int(r["table"])):float(r["ns_per_lookup"]) for r in rows}
    parts = [label(26, 68, "Time per successful lookup on two tables with identical keys in every hash slot. Lower is faster.", 16, GRAY)]
    for x, t in [(26,"Keys"),(158,"Probe order"),(350,"Records in key order"),(588,"Shuffled records"),(852,"Saving")]:
        parts.append(label(x, 109, t, 16, GRAY, 600))
    for i, (n, order) in enumerate([(100000,"keys"),(100000,"shuffled"),(800000,"keys"),(800000,"shuffled")]):
        y = 121 + i*55
        times = [values[n,order,j] for j in range(2)]
        parts.extend([label(26,y+31,f'{n//1000}k',18,INK,600),
                      label(158,y+31,"Sequential" if order=="keys" else "Shuffled",18)])
        for j,v in enumerate(times):
            x = 344 + j*239
            faster = v == min(times)
            parts.extend([box(x,y,222,46,LIGHT if faster else "#e8edf3"),
                          label(x+111,y+30,f'{v:.2f} ns',20,TEAL if faster else GRAY,700 if faster else 400,"middle")])
        parts.append(label(852,y+31,f'{100*(1-min(times)/max(times)):.1f}%',18,TEAL,650))
    parts.append(label(26,372,"Saving compares the faster layout in each row with the slower one. Bold cells mark the faster layout.",16,GRAY))
    figure("lookup-locality",393,"The faster layout changes when the probe order changes",
           "Key order wins for sequential probes. Shuffled record order wins for the matching shuffled probes.",parts)


def variants():
    rows = data("timings.csv")
    times = {r["variant"]:r for r in rows if r["fork"]=="all" and r["metric"]=="elapsed" and r["reference"]=="base"}
    parts = [label(26, 68, "Existing group, one non-null INTEGER key. The SUM input path stays the same in every variant.",16,GRAY),
             label(26, 107, "Variant", 16, GRAY, 600), label(180,107,"Lookup after choosing a candidate",16,GRAY,600),
             label(930,107,"Median time saved",16,GRAY,600,"end")]
    for i,(key,name,steps) in enumerate([
        ("base","Stock logic",["Group ID","Record","Generated equality"]),
        ("raw","Raw integer",["Group ID","Record","Integer equality"]),
        ("packed","Packed",["Key and group ID in one slot","Integer equality"]),
        ("dense","Dense",["Key indexes the ID array directly"])
    ]):
        y = 123 + i*62
        parts.append(label(26,y+30,name,17,INK,650))
        x = 180
        widths = {3:[119,111,218],2:[264,218],1:[516]}[len(steps)]
        for j,(step,w) in enumerate(zip(steps,widths)):
            parts.extend([box(x,y,w,46,BLUE if i==0 else LIGHT if i<3 else SAND),
                          label(x+w/2,y+29,step,16,INK,500,"middle")])
            x += w
            if j+1<len(steps):
                parts.append(link(x+6,y+23,x+28))
                x += 34
        percent = float(times[key]["paired_med"])
        parts.append(label(930,y+30,"Reference" if i==0 else f"{percent:.1f}%",19,GRAY if i==0 else TEAL if i<3 else AMBER,650,"end"))
    parts.extend([label(26,394,"Median paired change in full-query time against stock logic within the same modified JVMs.",16,GRAY),
                  label(26,419,"The dense variant skips candidate selection. It requires the known key range 0–99,999.",16,AMBER)])
    figure("lookup-variants",440,"What a specialized INTEGER lookup removes",
           "Raw replaces generic comparison. Packed also removes the record read. Dense skips hashing.",parts)


if __name__ == "__main__":
    chain()
    locality()
    variants()
