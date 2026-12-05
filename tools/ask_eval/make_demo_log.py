"""Build the demo inspection log: a fictional resort, invented staff, real-world mess.

The layout copies a real housekeeping inspection workbook (one tab a day; Room,
Service, Housekeeper and Inspector columns; free-text notes), and so do its
quirks: header labels typed differently from tab to tab, one tab whose
Inspector header was left blank, names typed half a dozen ways and sometimes
misspelled, two people in one cell for a shared room or a trainee, the odd
duplicated row, and a TOTAL line at the bottom.

Every name, room and note here is made up. The real records stay private: they
hold real people's names and work counts.

Writes, into the folder it is given (a temporary one by default):
  demo_inspection_log.xlsx  the workbook, read by report_data.read_workbook
  truth.json                what really happened, for run_eval.py only
"""
import datetime as dt
import json
import random
from pathlib import Path

from openpyxl import Workbook

R = random.Random(20261205)
START, END = dt.date(2026, 10, 1), dt.date(2026, 11, 30)

HOUSEKEEPERS = [
    "Rosa Delgado", "Luis Paredes", "Luis Ortiz", "Marisol Ortega", "Beatriz Lemus",
    "Hector Villalobos", "Yesenia Cruz", "Tomas Aguilar", "Gloria Benitez", "Ramon Esquivel",
    "Karla Montes", "Pedro Salinas", "Lucia Navarro", "Esteban Rios", "Maribel Tovar",
    "Julio Cardenas", "Sandra Ibarra", "Fabiola Reyes", "Oscar Medrano", "Teresa Quintero",
    "Wendy Soto", "Martin Fuentes", "Diana Lozano", "Ernesto Valdez",
]
INSPECTORS = ["Carmen Rivas", "Iris Montoya", "Silvia Prado", "Andrea Bustos", "Felipe Moreno", "Nora Castaneda"]
TRAINING = {  # trainee -> (trainer, last day of training)
    "Iris Montoya": ("Carmen Rivas", dt.date(2026, 10, 18)),
    "Wendy Soto": ("Gloria Benitez", dt.date(2026, 10, 11)),
}

# Rooms: building, floor, unit, lock-off letter -> "2307B"
ROOMS = []
for b, floors in ((1, 4), (2, 4), (3, 3)):
    for f in range(1, floors + 1):
        for u in range(1, 9):
            for letter in "AB" + ("C" if (b + f + u) % 3 == 0 else ""):
                ROOMS.append(f"{b}{f}{u:02d}{letter}")

NOTES = {  # category -> phrasings the team might type
    "carpet": ["Carpet stain by the bed, sent to ENG", "carpet stain living rm", "Stain on carpet - needs shampoo"],
    "pet": ["Pet room - extra vacuum", "PET ROOM, dog hair on sofa", "pet stay, lint roll furniture"],
    "lost": ["Guest left a jacket, sent to lost & found", "Left charger in nightstand -> L&F", "lost and found: kids shoes"],
    "broken": ["Broken lamp, work order put in", "TV remote missing, wo submitted", "Shower door off track - ENG"],
    "late": ["Late checkout 1pm", "LCO 12:30", "late check out approved 2pm"],
    "dnd": ["DND, could not service", "Do not disturb all day", "Refused service"],
    "early": ["Early arrival - priority", "VIP early check-in, do first", "early arrival 1pm"],
}
RECLEAN = ["Re-clean: hair in shower", "Re-clean: dust on headboard", "Re-clean: dishes in dishwasher", "Re-clean: missing towels"]


def typed(name, day_seed):
    """One of the ways a person's name gets typed into the sheet."""
    first, last = name.split()
    r = random.Random(f"{name}{day_seed}")
    if first == "Luis":  # two Luises: the team always adds the initial
        return r.choice([f"Luis {last[0]}.", f"Luis {last[0]}", f"luis {last.lower()}"])
    # The ways the team types names. Not initial-first ("A. Bustos"): report_data.is_name
    # needs a first word of two letters or more, so the Report reads such a cell as no one.
    options = [first, f"{first} {last[0]}.", f"{first} {last[0]}", name, first.lower(), last]
    t = r.choice(options)
    if r.random() < 0.06 and len(first) > 4:  # a typo, swapping two letters
        i = r.randrange(1, len(first) - 2)
        t = t.replace(first, first[:i] + first[i + 1] + first[i] + first[i + 2:])
    return t


def days():
    d = START
    while d <= END:
        yield d
        d += dt.timedelta(days=1)


def tab_name(d, i):
    """Mostly "Oct 14"; every seventh tab typed another way, as people do."""
    styles = [f"{d.strftime('%b')} {d.day}", f"{d.strftime('%b').upper()} {d.day}",
              f"{d.strftime('%B')} {d.day}", f"{d.month}-{d.day:02d}"]
    return styles[0] if i % 7 else styles[(i // 7) % 4]


def main(out):
    OUT = Path(out)
    OUT.mkdir(parents=True, exist_ok=True)
    off = {p: R.sample(range(7), 2) for p in HOUSEKEEPERS + INSPECTORS}  # two days off a week
    wb = Workbook()
    wb.remove(wb.active)
    truth = []
    persistent_note = {}  # a carpet stain or broken item comes back on the next visit
    for i, d in enumerate(days()):
        wd = d.weekday()
        busy = 1.35 if wd in (5, 6, 0) else 1.0
        n_fc, n_ds = int(R.randint(32, 60) * busy), R.randint(14, 34)
        rooms = R.sample(ROOMS, n_fc + n_ds + R.randint(0, 10))
        fc, ds, extra = rooms[:n_fc], rooms[n_fc:n_fc + n_ds], rooms[n_fc + n_ds:]
        jobs = [(r, "Full Clean") for r in fc] + [(r, "Daily Service") for r in ds]
        jobs += [(r, "Dust n Vac") for r in extra[: max(0, len(extra) - 2)]]
        if R.random() < 0.25:
            jobs.append((extra[-1] if extra else R.choice(ROOMS), "Deep Clean"))
        jobs.sort(key=lambda j: (j[0][0], j[0][1], j[0]))  # by building and floor, like a route

        hks = [p for p in HOUSEKEEPERS if wd not in off[p] and not (p == "Wendy Soto" and d < dt.date(2026, 10, 5))]
        rqs = [p for p in INSPECTORS if wd not in off[p] and not (p == "Iris Montoya" and d < dt.date(2026, 10, 3))]
        R.shuffle(hks)
        trainees = {t: tr for t, (tr, until) in TRAINING.items() if d <= until and t in hks + rqs and tr in hks + rqs}
        hks = [p for p in hks if p not in trainees]
        rqs = [p for p in rqs if p not in trainees]

        # Housekeepers: a Full Clean is about 3x the work of a Daily Service
        load = {p: 0 for p in hks}
        assign = []
        for room, svc in jobs:
            p = min(hks, key=lambda x: (load[x], R.random()))
            load[p] += {"Full Clean": 3, "Deep Clean": 5}.get(svc, 1)
            people = [p] + [t for t, tr in trainees.items() if tr == p and t in HOUSEKEEPERS]
            assign.append([room, svc, people])
        # Inspectors: rounds of up to 13 Full Cleans, Dust n Vac and Deep Cleans
        to_inspect = [a for a in assign if a[1] != "Daily Service"]
        for k, a in enumerate(to_inspect):
            p = rqs[(k // 13) % len(rqs)]
            a.append([p] + [t for t, tr in trainees.items() if tr == p and t in INSPECTORS])
        for a in assign:
            if len(a) == 3:
                a.append([])

        ws = wb.create_sheet(tab_name(d, i))
        hk_label = ["HSKP", "HSK", "Housekeeper", "HKP", "Housekeeping"][i % 5]
        rqs_label = ["RQS", "Inspector", "RQS", "RQS "][i % 4] if i != 23 else None  # one tab lost its label
        ws.append([f"DAILY INSPECTIONS - {d.strftime('%A %B %d').upper()}"])
        ws.append(["Room", "Service", "Current Guest", hk_label, rqs_label, "Time In", "Time Insp", "Status", "Notes"])
        row = 3
        for room, svc, hk_people, rqs_people in assign:
            status, note = "OK", ""
            key = room
            if key in persistent_note and R.random() < 0.7:
                note = persistent_note.pop(key)
            elif R.random() < 0.16:
                cat = R.choice(list(NOTES))
                note = R.choice(NOTES[cat])
                if cat in ("carpet", "broken") and R.random() < 0.5:
                    persistent_note[key] = {"carpet": "Carpet shampooed, stain gone", "broken": "Fixed by ENG, checked"}[cat]
            if rqs_people and R.random() < 0.05:
                status, note = "Re-clean", R.choice(RECLEAN)
            hk_cell = "/".join(typed(p, d) for p in hk_people)
            rqs_cell = "/".join(typed(p, d) + (" (T)" if p in trainees else "") for p in rqs_people)
            t_in = f"{R.randint(8, 14)}:{R.choice(['00', '15', '30', '45'])}"
            t_insp = f"{int(t_in.split(':')[0]) + R.randint(1, 2)}:{R.choice(['05', '20', '40', '55'])}" if rqs_people else ""
            guest = R.choice(["Smith party", "Owner", "Exchange", "", "Garcia party", "Nguyen party"])
            ws.append([room, svc if R.random() > 0.04 else svc.upper(), guest, hk_cell, rqs_cell, t_in, t_insp, status, note])
            truth.append({"date": d.isoformat(), "room": room, "service": svc, "housekeepers": hk_people,
                          "inspectors": rqs_people, "status": status, "notes": note, "tab": ws.title, "row": row})
            row += 1
            if R.random() < 0.004:  # the odd row typed twice
                ws.append([room, svc, guest, hk_cell, rqs_cell, t_in, t_insp, status, note])
                row += 1
        ws.append([])
        ws.append(["TOTAL", len(assign)])

    wb.save(OUT / "demo_inspection_log.xlsx")
    json.dump(truth, open(OUT / "truth.json", "w"), indent=0)
    print(f"{len(wb.sheetnames)} tabs, {len(truth)} room rows, {len(ROOMS)} rooms")


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else "ask_eval_out")
