from odoo import api, fields, models


class DempstersBill(models.Model):
    """One invoice line from a Canada Bread statement. An order can have several
    bills, and a bill can be dated before its order, so this is not one-to-one."""

    _name = "dempsters.bill"
    _description = "Dempster's bill (statement line)"
    _order = "statement_date desc, invoice_date desc, id desc"

    invoice_number = fields.Char(required=True)
    invoice_date = fields.Date()
    due_date = fields.Date()
    reference = fields.Char("Reference", index=True, help="The Reference Number column on the statement.")
    amount = fields.Float(digits="Product Price")
    statement_date = fields.Date()
    paid = fields.Boolean()
    order_id = fields.Many2one("dempsters.order", string="Order", index=True, ondelete="set null",
                               help="Which pick-up order this bill is for.")
    statement_file = fields.Binary(attachment=True)
    statement_filename = fields.Char()
