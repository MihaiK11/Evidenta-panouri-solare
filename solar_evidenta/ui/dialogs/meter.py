"""Contor: ghidul de citire și lista cifrelor care se citesc."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGridLayout,
                               QGroupBox, QLabel, QLineEdit, QPushButton, QVBoxLayout)

KINDS = {
    "import": "Consum din rețea",
    "export": "Injectat în rețea",
    "production": "Producție panouri",
    "other": "Altceva",
}


class RegistersDialog(QDialog):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Ce se citește")
        self.resize(560, 320)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Tipul spune aplicației cum să folosească registrul în calcule "
                             "și în verificarea facturii."))
        self.rows: list[tuple] = []
        self.grid = QGridLayout()
        for c, h in enumerate(["Nume", "Tip", "Activ"]):
            self.grid.addWidget(QLabel(f"<b>{h}</b>"), 0, c)
        for reg in repo.registers():
            self._add_row(reg)
        lay.addLayout(self.grid)

        add_box = QGroupBox("Registru nou")
        form = QFormLayout(add_box)
        self.new_name = QLineEdit()
        self.new_kind = QComboBox()
        for k, v in KINDS.items():
            self.new_kind.addItem(v, k)
        add_btn = QPushButton("Adaugă")
        add_btn.clicked.connect(self._add)
        form.addRow("Nume:", self.new_name)
        form.addRow("Tip:", self.new_kind)
        form.addRow("", add_btn)
        lay.addWidget(add_box)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _add_row(self, reg) -> None:
        r = len(self.rows) + 1
        name = QLineEdit(reg.name)
        kind = QComboBox()
        for k, v in KINDS.items():
            kind.addItem(v, k)
        kind.setCurrentIndex(list(KINDS).index(reg.kind))
        active = QCheckBox()
        active.setChecked(reg.active)
        self.grid.addWidget(name, r, 0)
        self.grid.addWidget(kind, r, 1)
        self.grid.addWidget(active, r, 2)
        self.rows.append((reg, name, kind, active))

    def _add(self) -> None:
        name = self.new_name.text().strip()
        if not name:
            return
        rid = self.repo.add_register(name, self.new_kind.currentData())
        self._add_row(next(r for r in self.repo.registers() if r.id == rid))
        self.new_name.clear()

    def _save(self) -> None:
        for reg, name, kind, active in self.rows:
            reg.name = name.text().strip() or reg.name
            reg.kind = kind.currentData()
            reg.active = active.isChecked()
            self.repo.update_register(reg)
        self.accept()


GUIDE_HTML = """
<h3>Contorul RED-Nord (LUNA LUN23, import-export)</h3>
<p>Ecranul trece singur prin valori, câte câteva secunde fiecare. Dacă vrei să treci mai repede,
apasă scurt <b>butonul albastru</b>. Codul e sus, în stânga; cifra, mare, dedesubt.</p>
<table cellspacing=0 cellpadding=5 border=1 style='border-collapse:collapse'>
<tr><th>Cod</th><th>Ce e</th><th>Se notează?</th></tr>
<tr><td><b>1.8.0</b></td><td>Total energie <b>luată din rețea</b> (consum, A+)</td><td>✅ la „Consum din rețea”</td></tr>
<tr><td><b>2.8.0</b></td><td>Total energie <b>dată în rețea</b> (vândută, A−)</td><td>✅ la „Injectat în rețea”</td></tr>
<tr><td>1.8.1 / 1.8.2</td><td>Consumul pe tarife (zi / noapte), dacă apar</td><td>nu e nevoie</td></tr>
<tr><td>0.9.1</td><td>Ora din contor</td><td>nu</td></tr>
<tr><td>0.9.2</td><td>Data din contor</td><td>nu</td></tr>
<tr><td>F.F.0</td><td>Registrul de erori. Normal: <b>00000000</b></td><td>doar dacă e altceva — fă o poză</td></tr>
</table>
<p><b>Simboluri:</b> „T1/T2” = tariful activ acum; „L1 L2 L3” = cele trei faze sunt prezente
(dacă una lipsește sau clipește, merită anunțat RED-Nord).</p>
<p><b>Zecimale:</b> scrie cifra cu tot cu zecimale, ca pe ecran (de ex. <i>9760,718</i>) —
aplicația acceptă virgulă sau punct.</p>
<h3>Invertorul (Sofar)</h3>
<p>Apasă <b>˅</b> până apare <b>„Total: … kWh”</b> (nu „Today”) și scrie cifra la „Total invertor”.</p>
<h3>Sfaturi</h3>
<ul>
<li>Citește ideal <b>pe 1 ale lunii</b>, contorul și invertorul în aceeași zi — așa comparațiile ies curate.</li>
<li>Fă și o poză ecranului: dacă ceva nu se potrivește la factură, ai dovada.</li>
<li>Nu deschide cutia sigilată și nu rupe plomba — e interzis și periculos.</li>
<li>Diferențe mici (1–3%) între contor, invertor și aplicație sunt normale; pentru bani contează contorul și factura.</li>
</ul>
"""


class MeterGuideDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cum citesc contorul")
        self.resize(640, 620)
        lay = QVBoxLayout(self)
        from PySide6.QtWidgets import QTextBrowser
        text = QTextBrowser()
        text.setHtml(GUIDE_HTML)
        lay.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.button(QDialogButtonBox.Close).setText("Închide")
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
