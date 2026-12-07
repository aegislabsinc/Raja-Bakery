import base64
import datetime
import io

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from ..models.order import next_pickup_date
from ..wizard.price_list_import import parse_price_list


def _price_list_xlsx(rows):
    """A small price list laid out like the real one (title row, heading row,
    category rows, then products)."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["BIMBO CANADA FRESH BAKERY PRODUCT LIST"])
    ws.append(["PRODUCT CODE / CODE PRODUIT", "EN", "FR", "PACK", "WEIGHT", "TRAY", "Unit Cost", "Tray Cost"])
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@tagged("post_install", "-at_install")
class TestDempstersOrder(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Order = cls.env["dempsters.order"]
        cls.Product = cls.env["product.product"]
        # Tests must not depend on orders already in this database.
        cls.Order.search([]).unlink()

    # --- check 2 and 3: seed data ------------------------------------------

    def test_seed_catalogue(self):
        products = self.env["product.template"].search([("dempsters_is_product", "=", True)])
        self.assertEqual(len(products), 70)
        self.assertFalse(any(products.mapped("sale_ok")),
                         "Dempster's products must not be matched as the bakery's own sellable products")
        regulars = self.Product.search([("dempsters_is_regular", "=", True)],
                                       order="dempsters_regular_sequence")
        # Raja's 12 items on the current sheet, then 5 more from the old invoice list.
        self.assertEqual(len(regulars), 17)
        self.assertEqual(regulars[0].dempsters_item_code, "121899")
        self.assertEqual(regulars[11].dempsters_item_code, "129705")
        self.assertEqual(regulars[12:].mapped("dempsters_item_code"),
                         ["920946", "118129", "118131", "122009", "122002"])
        self.assertEqual(self.Product.search([("dempsters_item_code", "=", "950800")])
                         .dempsters_print_description(), "DEMP NEMS PROTEIN 600G")

    def test_find_product_by_item_code(self):
        found = self.Product.name_search("121899")
        self.assertEqual(len(found), 1)

    def test_first_order_uses_regulars_at_zero(self):
        order = self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        order._fill_lines_from_last_order()
        self.assertEqual(len(order.line_ids), 17)
        self.assertEqual(set(order.line_ids.mapped("quantity")), {0})
        self.assertEqual(order.line_ids[0].item_code, "121899")
        self.assertEqual(order.name, "Friday Dec 11, 2026")
        self.assertEqual(order.pickup_day, "Friday")

    # --- check 5: copy from the last order ---------------------------------

    def test_next_order_copies_last(self):
        first = self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        first._fill_lines_from_last_order()
        first.line_ids[0].quantity = 1000
        first.line_ids[1].quantity = 900
        # An item that is not a usual item still carries over when it was ordered.
        other = self.Product.search([("dempsters_is_regular", "=", False), ("dempsters_is_product", "=", True)],
                                    limit=1)
        self.env["dempsters.order.line"].create(
            {"order_id": first.id, "product_id": other.id, "quantity": 50, "sequence": 500})
        second = self.Order.create({"pickup_date": datetime.date(2026, 12, 14)})
        second._fill_lines_from_last_order()
        self.assertEqual(len(second.line_ids), 18, "every usual item, plus the extra item ordered last time")
        self.assertEqual(second.line_ids[:2].mapped("previous_quantity"), [1000, 900])
        self.assertEqual(second.line_ids[:2].mapped("quantity"), [1000, 900], "starts as a copy, still editable")
        self.assertEqual(second.line_ids[-1].product_id, other)
        self.assertEqual(second.line_ids[-1].quantity, 50)
        self.assertFalse(any(second.line_ids.mapped("changed")))
        second.line_ids[0].quantity = 1200
        self.assertEqual(second.line_ids[:2].mapped("changed"), [True, False])
        second.line_ids[1].quantity = 0
        self.assertEqual(second.total_units, 1250)

    def test_add_other_items(self):
        order = self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        order._fill_lines_from_last_order()
        others = self.Product.search([("dempsters_is_regular", "=", False), ("dempsters_is_product", "=", True)],
                                     limit=2)
        wizard = self.env["dempsters.add.items"].with_context(
            **order.action_add_items()["context"]).create({})
        self.assertNotIn(order.line_ids[0].product_id, wizard.available_product_ids,
                         "items already on the order are not offered again")
        self.assertIn(others[0], wizard.available_product_ids)
        wizard.product_ids = others | order.line_ids[0].product_id
        wizard.action_add()
        self.assertEqual(len(order.line_ids), 19, "the one already on the order is not added twice")
        self.assertEqual(order.line_ids[-2:].mapped("quantity"), [0, 0])

    # --- check 6: pick-up date ---------------------------------------------

    def test_next_pickup_date(self):
        d = datetime.date
        self.assertEqual(next_pickup_date(d(2026, 12, 6)), d(2026, 12, 7))    # Sunday -> Monday
        self.assertEqual(next_pickup_date(d(2026, 12, 8)), d(2026, 12, 10))   # Tuesday -> Thursday
        self.assertEqual(next_pickup_date(d(2026, 12, 11)), d(2026, 12, 14))  # Friday -> Monday
        self.assertEqual(next_pickup_date(d(2026, 12, 9)), d(2026, 12, 10))   # Wednesday -> Thursday
        self.assertEqual(next_pickup_date(d(2026, 12, 7)), d(2026, 12, 8))    # Monday -> Tuesday

    # --- check 7: one order per pick-up day (cancelled ones don't count) ---

    def test_one_order_per_day(self):
        self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        with self.assertRaises(ValidationError):
            self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})

    def test_day_reusable_after_cancel(self):
        first = self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        first.action_cancel()
        self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        with self.assertRaises(ValidationError):
            first.action_draft()

    def test_new_order_action_reuses_existing(self):
        self.Order.action_new_order()
        before = self.Order.search_count([])
        self.Order.action_new_order()
        self.assertEqual(self.Order.search_count([]), before)

    # --- tray warning ------------------------------------------------------

    def test_tray_warning_is_soft(self):
        order = self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        order._fill_lines_from_last_order()
        bun = order.line_ids.filtered(lambda l: l.item_code == "121917")
        bun.quantity = 200  # tray of 6 on the price list
        self.assertTrue(bun.tray_warning)
        self.assertEqual(order.tray_warning_count, 1)
        bun.quantity = 204
        self.assertFalse(bun.tray_warning)

    # --- ordering: no email, the order is just saved ------------------------

    def test_mark_ordered_and_back(self):
        order = self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        order._fill_lines_from_last_order()
        with self.assertRaises(UserError):
            order.action_mark_ordered()  # every line is 0
        order.line_ids[0].quantity = 10
        order.action_mark_ordered()
        self.assertEqual(order.state, "ordered")
        self.assertTrue(order.sent_datetime)
        order.line_ids[0].quantity = 12  # not locked: Raja sometimes adjusts
        order.action_draft()
        self.assertEqual(order.state, "draft")

    # --- check 4: the PDF --------------------------------------------------

    def test_pdf_file_name_uses_pickup_day(self):
        report = self.env.ref("bakery_dempsters_order.action_report_order")
        friday = self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        monday = self.Order.create({"pickup_date": datetime.date(2026, 12, 14)})
        from odoo.tools.safe_eval import safe_eval
        names = [safe_eval(report.print_report_name, {"object": o}) for o in (friday, monday)]
        self.assertEqual(names, ["Raja Bakery - Friday order", "Raja Bakery - Monday order"])

    def test_pdf_lists_only_ordered_lines(self):
        order = self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        order._fill_lines_from_last_order()
        order.line_ids[0].quantity = 1000
        order.line_ids[1].quantity = 0
        html = self.env["ir.actions.report"]._render_qweb_html(
            "bakery_dempsters_order.report_order", order.ids)[0].decode()
        self.assertIn("DEMP BREAD 100PCT WW 675G", html)
        self.assertIn("1,000", html)
        self.assertIn("Product list and quantities", html)
        self.assertNotIn("DEMPSTERS BREAD WH 675G", html)
        self.assertNotIn("Dec 11", html, "no date on the sheet")

    # --- check 10: bills ---------------------------------------------------

    def test_bills_link_to_orders(self):
        order = self.Order.create({"pickup_date": datetime.date(2026, 11, 26)})
        order._fill_lines_from_last_order()
        order.line_ids[0].quantity = 100  # 100 x $1.80 = 180
        self.assertAlmostEqual(order.estimated_total, 180.0)
        Bill = self.env["dempsters.bill"]
        for number, amount in (("1", 100.0), ("2", 60.0), ("3", 30.0)):
            Bill.create({"invoice_number": number, "order_id": order.id, "amount": amount})
        Bill.create({"invoice_number": "9", "amount": 5.0})  # not for this order
        order.invalidate_recordset()
        self.assertEqual(order.bill_count, 3)
        self.assertAlmostEqual(order.billed_total, 190.0)
        self.assertAlmostEqual(order.billed_difference, 10.0)

    # --- check 2: price list import ----------------------------------------

    def test_import_is_repeatable_and_reports_changes(self):
        rows = [
            [None, "BAGELS", "BAGELS"],
            [999001, "Test Bagel®", "Bagel", 6, "450g", 12, 2.0, 24.0],
            [None, "BREAD", "PAIN"],
            ["999002", "Test Bread", "Pain", "17+2", "675g", 10, 1.8, 18.0],
        ]
        wizard = self.env["dempsters.price.list.import"].create(
            {"file": base64.b64encode(_price_list_xlsx(rows)), "filename": "x.xlsx"})
        wizard.action_import()
        self.assertIn("2</b> new", wizard.result)
        t = self.env["product.template"].search([("dempsters_item_code", "=", "999001")])
        self.assertEqual(t.name, "Test Bagel")
        self.assertEqual(t.dempsters_category, "BAGELS")
        t.dempsters_order_description = "MY OWN NAME"
        t.dempsters_is_regular = True

        wizard2 = self.env["dempsters.price.list.import"].create(
            {"file": base64.b64encode(_price_list_xlsx(rows)), "filename": "x.xlsx"})
        wizard2.action_import()
        self.assertIn("0</b> new", wizard2.result)
        self.assertIn("0</b> price changes", wizard2.result)

        rows[1][6] = 2.25
        wizard3 = self.env["dempsters.price.list.import"].create(
            {"file": base64.b64encode(_price_list_xlsx(rows)), "filename": "x.xlsx"})
        wizard3.action_import()
        self.assertIn("1</b> price changes", wizard3.result)
        self.assertIn("$2.00", wizard3.result)
        self.assertIn("$2.25", wizard3.result)
        self.assertEqual(t.dempsters_order_description, "MY OWN NAME", "never overwritten")
        self.assertTrue(t.dempsters_is_regular)

    def test_old_order_keeps_its_price_after_import(self):
        order = self.Order.create({"pickup_date": datetime.date(2026, 12, 11)})
        order._fill_lines_from_last_order()
        line = order.line_ids[0]
        line.quantity = 10
        old = line.unit_cost
        line.product_id.product_tmpl_id.dempsters_unit_cost = old + 1
        line.invalidate_recordset()
        self.assertEqual(line.unit_cost, old)

    def test_archive_missing(self):
        rows = [[999010, "Gone Soon", "x", 1, "1g", 1, 1.0, 1.0]]
        self.env["dempsters.price.list.import"].create(
            {"file": base64.b64encode(_price_list_xlsx(rows))}).action_import()
        rows2 = [[999011, "Other", "x", 1, "1g", 1, 1.0, 1.0]]
        self.env["dempsters.price.list.import"].create(
            {"file": base64.b64encode(_price_list_xlsx(rows2)), "archive_missing": True}).action_import()
        gone = self.env["product.template"].with_context(active_test=False).search(
            [("dempsters_item_code", "=", "999010")])
        self.assertFalse(gone.active)

    def test_formula_without_cached_value_is_a_clear_error(self):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["title"])
        ws.append(["PRODUCT CODE"])
        ws.append([999020, "Formula Bread", "x", 1, "1g", 1, "=[1]Sheet!A1", "=[1]Sheet!B1"])
        buf = io.BytesIO()
        wb.save(buf)
        with self.assertRaisesRegex(UserError, "Open the file in Excel"):
            parse_price_list(buf.getvalue())
