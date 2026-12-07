import base64
import io
import re

from odoo import fields, models
from odoo.exceptions import UserError
from odoo.tools import html_escape

HEADER_FIRST_CELL = "PRODUCT CODE"


def _clean_name(text):
    """Tidy a name from the price list: no (R)/TM marks, straight apostrophes,
    single spaces. Used for both the English and French names."""
    text = str(text or "")
    for mark in ("®", "™"):
        text = text.replace(mark, "")
    text = text.replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", text).strip()


def _text(value):
    if value is None:
        return False
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip() or False


def parse_price_list(content):
    """Read a Bimbo price list (.xlsx bytes) into a list of product dicts.

    Rows with no code and a name are category headers; the title and column
    heading rows are skipped. Cost cells are formulas that point at another
    workbook, so the cached values are read; if a cost has no cached value the
    file was never saved by Excel after calculating, and that is reported.
    """
    try:
        import openpyxl
    except ImportError as exc:  # pragma: no cover
        raise UserError("The server can't read Excel files (openpyxl is missing).") from exc
    try:
        values = openpyxl.load_workbook(io.BytesIO(content), data_only=True).active
        formulas = openpyxl.load_workbook(io.BytesIO(content), data_only=False).active
    except Exception as exc:
        raise UserError(f"That doesn't look like an Excel (.xlsx) file: {exc}") from exc

    products, category = [], False
    for row_no, row in enumerate(values.iter_rows(values_only=True), start=1):
        row = list(row) + [None] * (8 - len(row))
        code, name = row[0], row[1]
        code_text = _text(code)
        if code_text is False:
            if name and not any(row[3:8]):
                category = _clean_name(name)  # a category header
            continue
        if not code_text.isdigit():
            continue  # the title or column-heading row
        cost, tray_cost = row[6], row[7]
        if cost is None:
            cell = formulas.cell(row=row_no, column=7).value
            if isinstance(cell, str) and cell.startswith("="):
                raise UserError(
                    f"The cost for {code_text} is a formula with no saved value. "
                    "Open the file in Excel, save it, then import it again.")
        products.append({
            "code": code_text,
            "name": _clean_name(name),
            "name_fr": _clean_name(row[2]),
            "category": category,
            "pack_size": _text(row[3]),
            "weight": _text(row[4]),
            "tray_count": int(row[5] or 0),
            "unit_cost": float(cost or 0.0),
            "tray_cost": float(tray_cost or 0.0),
        })
    if not products:
        raise UserError("No products found in that file.")
    return products


class PriceListImport(models.TransientModel):
    _name = "dempsters.price.list.import"
    _description = "Import Dempster's price list"

    file = fields.Binary("Price list (.xlsx)", required=True)
    filename = fields.Char()
    archive_missing = fields.Boolean(
        "Archive products missing from this list",
        help="Products no longer on the list are archived (hidden), never deleted, "
             "so old orders still show them.")
    state = fields.Selection([("start", "Start"), ("done", "Done")], default="start")
    result = fields.Html(readonly=True)

    def action_import(self):
        self.ensure_one()
        products = parse_price_list(base64.b64decode(self.file))
        Template = self.env["product.template"].sudo().with_context(active_test=False)
        existing = {t.dempsters_item_code: t for t in Template.search([("dempsters_item_code", "!=", False)])}

        new, changes, archived = [], [], []
        for item in products:
            vals = {
                "name": item["name"],
                "dempsters_name_fr": item["name_fr"],
                "dempsters_category": item["category"],
                "dempsters_pack_size": item["pack_size"],
                "dempsters_weight": item["weight"],
                "dempsters_tray_count": item["tray_count"],
                "dempsters_unit_cost": item["unit_cost"],
            }
            tmpl = existing.get(item["code"])
            if tmpl:
                # Never touch order_description, is_regular or regular_sequence.
                if abs(tmpl.dempsters_unit_cost - item["unit_cost"]) > 0.00001:
                    changes.append((item["code"], item["name"], tmpl.dempsters_unit_cost, item["unit_cost"]))
                if not tmpl.active:
                    vals["active"] = True
                tmpl.write(vals)
            else:
                Template.create(dict(
                    vals, dempsters_item_code=item["code"], dempsters_is_product=True,
                    type="consu", sale_ok=False))
                new.append(item["code"])

        if self.archive_missing:
            on_list = {p["code"] for p in products}
            for code, tmpl in existing.items():
                if code not in on_list and tmpl.active and tmpl.dempsters_is_product:
                    tmpl.active = False
                    archived.append(code)

        lines = [
            f"<p><b>{len(products)}</b> products read, <b>{len(new)}</b> new, "
            f"<b>{len(archived)}</b> archived, <b>{len(changes)}</b> price changes.</p>"]
        if changes:
            lines.append("<ul>" + "".join(
                f"<li>{html_escape(code)} {html_escape(name)}: ${old:.2f} &rarr; ${new_cost:.2f}</li>"
                for code, name, old, new_cost in changes) + "</ul>")
        self.write({"state": "done", "result": "".join(lines)})
        return {
            "type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id,
            "view_mode": "form", "target": "new",
        }
