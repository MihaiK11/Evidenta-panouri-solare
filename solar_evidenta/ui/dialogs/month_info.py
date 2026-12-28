"""Toate cifrele unei luni, ca text; apar în Sumar → „Grafic și explicații” când e aleasă o lună."""
from __future__ import annotations

from ...core.format import fmt, signed
from ...models import MonthSummary
from .. import theme


def info_html(s: MonthSummary) -> str:
    def row(name: str, value: float | None, unit: str, extra: str = "", bold: bool = False) -> str:
        text = "—" if value is None else f"{signed(value) if bold else fmt(value)} {unit}"
        if bold:
            name, text = f"<b>{name}</b>", f"<b>{text}</b>"
        note = f"<span style='color:{theme.c('muted')}'>{extra}</span>"
        return f"<tr><td>{name}</td><td align=right>&nbsp;&nbsp;{text}</td><td>&nbsp;&nbsp;{note}</td></tr>"

    inv = s.invoice
    price = f"{fmt(s.self_consumed_kwh)} kWh × {fmt(s.buy_price)} lei" \
        if s.self_consumed_kwh is not None and s.buy_price is not None else ""
    act = f"pe act: {fmt(inv.injected_total_kwh)} kWh" if inv and inv.injected_total_kwh is not None else "fără act"
    parts = [
        "<table cellspacing=3>",
        "<tr><td colspan=3><b>Energie</b></td></tr>",
        row("Produs de panouri", s.produced_kwh, "kWh", f"{s.production_days} din {s.days_in_month} zile au date"),
        row("Dat în rețea", s.exported_kwh, "kWh",
            f"de pe {s.exported_source}" + (f"; {act}" if s.exported_source != "factură" else "")),
        row("Folosit direct de casă", s.self_consumed_kwh, "kWh", "produs − dat în rețea"),
        row("Cumpărat din rețea", s.consumed_kwh, "kWh"),
        row("Consum total casă", s.house_consumption_kwh, "kWh", "folosit direct + cumpărat"),
        "<tr><td colspan=3><br><b>Bani</b></td></tr>",
        row("+ Primit pe vânzare", s.income_lei, "lei"),
        row("+ Economisit", s.self_consumed_value_lei, "lei", price),
        row("− Plătit la factură", s.cost_lei, "lei"),
        row("= Ieșim în plus", s.gain_lei, "lei", bold=True),
        "</table>"]
    if inv is None:
        parts.append(f"<p style='color:{theme.c('warn_fg')}'>⚠ Factura lunii nu e introdusă.</p>")
    if s.checks:
        parts.append("<p><b>De verificat</b></p><ul style='margin-left:-20px'>"
                     + "".join(f"<li>{x}</li>" for x in s.checks) + "</ul>")
    if s.self_note and s.self_note not in s.checks:
        parts.append(f"<p><b>*</b> {s.self_note}</p>")
    return "".join(parts)
