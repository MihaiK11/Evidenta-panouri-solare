"""Același calcul făcut de două ori: o dată după actul FEE-Nord, o dată după contor și aplicație."""
from __future__ import annotations

from dataclasses import dataclass, field, fields

from ..models import MonthSummary


@dataclass
class Totals:
    produced: float = 0.0
    exported: float = 0.0
    direct: float = 0.0
    bought: float = 0.0
    income: float = 0.0        # primit pe vânzare + compensații
    saving: float = 0.0
    cost: float = 0.0

    def add(self, other: "Totals") -> None:
        for f in fields(self):
            setattr(self, f.name, getattr(self, f.name) + getattr(other, f.name))

    def minus(self, other: "Totals") -> "Totals":
        return Totals(*(getattr(self, f.name) - getattr(other, f.name) for f in fields(self)))

    @property
    def house(self) -> float:
        return self.direct + self.bought

    @property
    def benefit(self) -> float:
        return self.income + self.saving

    @property
    def gain(self) -> float:
        return self.benefit - self.cost


@dataclass
class MonthDiff:
    month: str
    act_kwh: float
    meter_kwh: float
    estimated: bool
    sell_price: float | None
    act: Totals = field(default_factory=Totals)
    meter: Totals = field(default_factory=Totals)

    @property
    def kwh(self) -> float:
        """Cât arată contorul în plus față de act."""
        return self.meter_kwh - self.act_kwh

    @property
    def lei(self) -> float | None:
        return self.kwh * self.sell_price if self.sell_price is not None else None


@dataclass
class MonthRow:
    month: str
    totals: Totals
    estimated: bool = False
    note: str = ""             # de ce „folosit direct” e corectat sau necunoscut
    unknown: bool = False      # lipsesc date de producție: nu se știe cât s-a folosit direct


@dataclass
class Comparison:
    act: Totals = field(default_factory=Totals)
    meter: Totals = field(default_factory=Totals)
    used: Totals = field(default_factory=Totals)       # ce arată Sumarul: energia după contor, banii după act
    months: list[MonthDiff] = field(default_factory=list)
    act_rows: list[MonthRow] = field(default_factory=list)       # toate lunile cu act, și cele fără contor
    meter_rows: list[MonthRow] = field(default_factory=list)     # toate lunile cu contor, și cele fără act
    skipped: list[str] = field(default_factory=list)   # au act, dar nu au citiri 2.8.0
    no_act: list[str] = field(default_factory=list)    # au citiri, dar lipsesc kWh de pe act
    import_metered: bool = False                       # și cumpăratul e după contor (1.8.0)

    @property
    def unpaid_kwh(self) -> float:
        """Dat în rețea după contor, dar fără să apară pe acte (cu minus: actele arată mai mult)."""
        return self.meter.exported - self.act.exported

    @property
    def unpaid_lei(self) -> float:
        return self.meter.income - self.act.income


def _sell_price(s: MonthSummary) -> float | None:
    inv = s.invoice
    if inv.sell_price is not None:
        return inv.sell_price
    return s.injected_lei / inv.injected_kwh if s.injected_lei is not None and inv.injected_kwh else None


def _month_totals(s: MonthSummary, exported: float, bought: float, income: float) -> Totals:
    direct = s.produced_kwh - exported
    return Totals(s.produced_kwh, exported, direct, bought, income, direct * (s.buy_price or 0.0), s.cost_lei or 0.0)


def compare(rows: list[MonthSummary]) -> Comparison:
    """Totalurile și diferența: numai lunile care au și act, și citiri de contor (aceeași perioadă)."""
    c = Comparison()
    usable = []
    for s in rows:
        if s.invoice and s.invoice.injected_total_kwh is not None:
            act_kwh, bought, income = s.invoice.injected_total_kwh, s.consumed_kwh or 0.0, s.income_lei or 0.0
            if s.meter_export_kwh is None:       # fără contor: aceleași cifre (corectate) ca în cardurile din Sumar
                t = Totals(s.produced_kwh or 0.0, act_kwh, s.self_consumed_kwh or 0.0, bought, income,
                           s.self_consumed_value_lei or 0.0, s.cost_lei or 0.0)
                c.act_rows.append(MonthRow(s.month, t, note=s.self_note, unknown=s.self_consumed_kwh is None))
            elif s.produced_kwh is not None:
                c.act_rows.append(MonthRow(s.month, _month_totals(s, act_kwh, bought, income)))
        if s.produced_kwh is None or s.buy_price is None:
            continue
        if not s.invoice or s.invoice.injected_total_kwh is None:
            if s.meter_export_kwh is not None:
                c.no_act.append(s.month)
                c.meter_rows.append(MonthRow(s.month, _month_totals(
                    s, s.meter_export_kwh, s.consumed_kwh or 0.0, s.income_lei or 0.0), s.meter_estimated))
            continue
        if s.meter_export_kwh is None:
            c.skipped.append(s.month)
        else:
            usable.append(s)
    c.import_metered = bool(usable) and all(s.meter_import_kwh is not None for s in usable)
    for s in usable:
        act_kwh = s.invoice.injected_total_kwh
        diff = MonthDiff(s.month, act_kwh, s.meter_export_kwh, s.meter_estimated, _sell_price(s))
        c.months.append(diff)
        bought, cost, income = s.consumed_kwh or 0.0, s.cost_lei or 0.0, s.income_lei or 0.0
        meter_bought = s.meter_import_kwh if c.import_metered else bought
        diff.act = _month_totals(s, act_kwh, bought, income)
        diff.meter = _month_totals(s, s.meter_export_kwh, meter_bought, income + (diff.lei or 0.0))
        c.meter_rows.append(MonthRow(s.month, diff.meter, s.meter_estimated))
        c.act.add(diff.act)
        c.meter.add(diff.meter)
        u = c.used
        u.produced += s.produced_kwh
        u.exported += s.exported_kwh or 0.0
        u.direct += s.self_consumed_kwh or 0.0
        u.saving += s.self_consumed_value_lei or 0.0
        u.bought += bought
        u.cost += cost
        u.income += income
    c.meter_rows.sort(key=lambda r: r.month)
    return c
