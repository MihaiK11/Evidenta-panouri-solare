"""Fereastra care explică steluța (*): ce ieșea din calcul, ce am pus în loc și de ce."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from ...core.format import days_text, fmt, month_label
from ...models import MonthSummary
from .. import theme
from ..widgets import scrollable

STAR_HINT = "* = cifră corectată sau necunoscută: click pe ea ca să vezi de ce"


def month_html(s: MonthSummary) -> str:
    source = f"de pe {s.exported_source}"
    unknown = s.self_consumed_kwh is None
    now = "nu se știe" if unknown else f"{fmt(s.self_consumed_kwh)} kWh"

    def row(name: str, value: str, bold: bool = False) -> str:
        b, e = ("<b>", "</b>") if bold else ("", "")
        return f"<tr><td>{b}{name}{e}</td><td align=right>&nbsp;&nbsp;&nbsp;{b}{value}{e}</td></tr>"

    sums = ("<table cellspacing=2>"
            + row("Produs de panouri", f"{fmt(s.produced_kwh)} kWh")
            + row(f"− Dat în rețea ({source})", f"{fmt(s.exported_kwh)} kWh")
            + row("= Folosit direct, cum ieșea din calcul", f"{fmt(s.self_raw_kwh)} kWh")
            + row("Ce arată aplicația", now, True) + "</table>")

    if unknown:
        why = ("Casa nu poate folosi mai puțin de zero. Aici iese cu minus pentru că lipsesc datele de producție din "
               f"{days_text(s.days_in_month - s.production_days)}: panourile au produs mai mult decât știe aplicația.")
        did = "Nu am inventat o cifră. Luna nu are „Economisit”, deci câștigul real e puțin mai mare decât cel arătat."
        fix = "Completează zilele lipsă în Producție sau adu-le din Solarman."
    elif s.self_raw_kwh < 0:
        why = ("Casa nu poate folosi mai puțin de zero, iar panourile nu pot da în rețea mai mult decât au produs. "
               + ("Cel mai probabil, factura nu e socotită exact de pe 1 până la sfârșitul lunii, "
                  "iar câțiva kWh dintr-o lună vecină au intrat aici."
                  if s.exported_source == "factură" else
                  "Cel mai probabil, contorul a fost citit cu câteva zile mai devreme sau mai târziu de 1 ale lunii."))
        did = f"Am pus 0. {s.self_note}"
        if s.self_unsolved_kwh:
            did += (f" Pentru {fmt(s.self_unsolved_kwh)} kWh nu am găsit loc în lunile vecine: "
                    "verifică aici producția și kWh vânduți.")
        fix = "Citește contorul (2.8.0) pe 1 ale fiecărei luni și scrie-l în pagina Contor."
    else:
        why = "Într-o lună vecină s-a trecut ca vândut mai mult decât s-a produs. Diferența ține, cel mai probabil, de luna asta."
        did = s.self_note
        fix = "Citește contorul (2.8.0) pe 1 ale fiecărei luni și scrie-l în pagina Contor."
    total = "" if unknown or s.self_unsolved_kwh else (
        " Pe toate lunile la un loc, kWh rămân aceiași: s-au mutat doar între luni.")
    return (f"<h3>{month_label(s.month)}</h3>{sums}"
            f"<p><b>De ce</b><br>{why}</p><p><b>Ce am făcut</b><br>{did}{total}</p>"
            f"<p><b>Ca să nu mai apară</b><br>{fix}</p>")


class AdjustmentsDialog(QDialog):
    def __init__(self, rows: list[MonthSummary], parent=None):
        super().__init__(parent)
        self.setWindowTitle("De ce are steluță")
        lay = QVBoxLayout(self)
        marked = [s for s in rows if s.self_note]
        self.text = QLabel("<hr>".join(month_html(s) for s in marked)
                           + f"<p style='color:{theme.c('muted')}'>„Economisit” = folosit direct × prețul de cumpărare, "
                             "deci se schimbă odată cu el. Banii primiți și plătiți nu sunt atinși. Corecția e o "
                             "aproximare făcută de aplicație, nu o cifră de pe factură.</p>")
        self.text.setTextFormat(Qt.RichText)
        self.text.setWordWrap(True)
        self.text.setAlignment(Qt.AlignTop)
        self.text.setContentsMargins(6, 0, 10, 0)
        lay.addWidget(scrollable(self.text))
        buttons = QDialogButtonBox()
        buttons.addButton("Am înțeles", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        lay.addWidget(buttons)
        self.resize(560, 420)
