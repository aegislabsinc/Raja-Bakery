import datetime

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

# Monday, Tuesday, Thursday, Friday (datetime.weekday(): Monday is 0).
PICKUP_WEEKDAYS = (0, 1, 3, 4)
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def next_pickup_date(today):
    """The first pick-up day strictly AFTER `today` (an order made on Sunday
    night is for Monday; one made on Tuesday night is for Thursday)."""
    day = today + datetime.timedelta(days=1)
    while day.weekday() not in PICKUP_WEEKDAYS:
        day += datetime.timedelta(days=1)
    return day


class DempstersOrder(models.Model):
    _name = "dempsters.order"
    _description = "Dempster's pick-up order"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "pickup_date desc, id desc"

    name = fields.Char(
        "Order", compute="_compute_name", store=True,
        help="Made from the pick-up date, for example 'Friday Dec 11, 2026'. "
             "Raja doesn't give its orders a number.")
    pickup_date = fields.Date(
        required=True, tracking=True, copy=False,
        default=lambda self: next_pickup_date(fields.Date.context_today(self)))
    pickup_day = fields.Char(compute="_compute_pickup_day", store=True)
    state = fields.Selection(
        [("draft", "Draft"), ("ordered", "Ordered"), ("cancel", "Cancelled")],
        default="draft", required=True, tracking=True, copy=False)
    line_ids = fields.One2many("dempsters.order.line", "order_id", "Lines", copy=True)
    owner_list_photo = fields.Image("Owner's marked-up list", max_width=1920, max_height=1920,
                                    help="The photo of the paper list, kept in case of a dispute.")
    sent_datetime = fields.Datetime("Ordered on", readonly=True, copy=False)
    note = fields.Text()

    total_units = fields.Integer(compute="_compute_totals", store=True)
    estimated_total = fields.Float(compute="_compute_totals", store=True, digits="Product Price")
    tray_warning_count = fields.Integer(compute="_compute_totals", store=True)

    bill_count = fields.Integer(compute="_compute_bills")
    billed_total = fields.Float(compute="_compute_bills", digits="Product Price")
    billed_difference = fields.Float("Billed minus estimated", compute="_compute_bills",
                                     digits="Product Price")

    # ---------------------------------------------------------------- computes

    @api.depends("pickup_date")
    def _compute_name(self):
        for order in self:
            order.name = (
                f"{DAY_NAMES[order.pickup_date.weekday()]} {order.pickup_date.strftime('%b %d, %Y')}"
                if order.pickup_date else "New order")

    @api.depends("pickup_date")
    def _compute_pickup_day(self):
        for order in self:
            order.pickup_day = DAY_NAMES[order.pickup_date.weekday()] if order.pickup_date else False

    @api.depends("line_ids.quantity", "line_ids.subtotal", "line_ids.tray_warning")
    def _compute_totals(self):
        for order in self:
            ordered = order.line_ids.filtered(lambda l: l.quantity > 0)
            order.total_units = sum(ordered.mapped("quantity"))
            order.estimated_total = sum(ordered.mapped("subtotal"))
            order.tray_warning_count = len(ordered.filtered("tray_warning"))

    def _compute_bills(self):
        Bill = self.env["dempsters.bill"]
        for order in self:
            bills = Bill.search([("order_id", "=", order.id)]) if order.id else Bill
            order.bill_count = len(bills)
            order.billed_total = sum(bills.mapped("amount"))
            order.billed_difference = order.billed_total - order.estimated_total if bills else 0.0

    # ------------------------------------------------------------- constraints

    @api.constrains("pickup_date", "state")
    def _check_one_order_per_day(self):
        for order in self.filtered(lambda o: o.state != "cancel"):
            clash = self.search([("pickup_date", "=", order.pickup_date), ("state", "!=", "cancel"),
                                 ("id", "!=", order.id)], limit=1)
            if clash:
                raise ValidationError(
                    f"There is already an order for {order.name}. "
                    "Open that one, or cancel it first.")

    # -------------------------------------------------------------- new orders

    @api.model
    def action_new_order(self):
        """Menu entry 'New Order': open the order for the next pick-up day,
        creating it from the most recent order if it doesn't exist yet."""
        pickup = next_pickup_date(fields.Date.context_today(self))
        existing = self.search([("pickup_date", "=", pickup), ("state", "!=", "cancel")], limit=1)
        order = existing or self.create({"pickup_date": pickup})
        if not existing:
            order._fill_lines_from_last_order()
        return {
            "type": "ir.actions.act_window",
            "res_model": "dempsters.order",
            "res_id": order.id,
            "view_mode": "form",
            "target": "current",
        }

    def _fill_lines_from_last_order(self):
        """Start from the last order and only enter the changes (the owner's
        own method). Every usual item is always listed (at last time's
        quantity, or 0), then anything else that was ordered last time."""
        self.ensure_one()
        last = self.search([("state", "!=", "cancel"), ("id", "!=", self.id)],
                           order="pickup_date desc, id desc", limit=1)
        last_quantity = {}
        extras = []
        for line in last.line_ids.sorted("sequence"):
            last_quantity[line.product_id.id] = line.quantity
        usual = self.env["product.product"].search(
            [("dempsters_is_regular", "=", True)], order="dempsters_regular_sequence, id")
        values = []
        for number, product in enumerate(usual, start=1):
            quantity = last_quantity.pop(product.id, 0)
            values.append({"order_id": self.id, "sequence": 10 * number, "product_id": product.id,
                           "quantity": quantity, "previous_quantity": quantity})
        # Items ordered last time that are not usual items still carry over.
        position = 10 * len(values)
        for line in last.line_ids.sorted("sequence"):
            if line.product_id.id in last_quantity and line.quantity > 0:
                position += 10
                values.append({"order_id": self.id, "sequence": position, "product_id": line.product_id.id,
                               "quantity": line.quantity, "previous_quantity": line.quantity})
        self.env["dempsters.order.line"].create(values)

    def action_add_items(self):
        """Open the readable list for adding items that are not on the order."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Add other items",
            "res_model": "dempsters.add.items",
            "view_mode": "form",
            "target": "new",
            "context": {"default_order_id": self.id},
        }

    # ---------------------------------------------------------------- workflow

    def action_mark_ordered(self):
        """For after the PDF has been sent to Dempster's: keeps a record of when."""
        for order in self.filtered(lambda o: o.state == "draft"):
            if not order.line_ids.filtered(lambda l: l.quantity > 0):
                raise UserError("Nothing to order: every line is 0.")
            order.write({"state": "ordered", "sent_datetime": fields.Datetime.now()})

    def action_draft(self):
        self.write({"state": "draft"})

    def action_cancel(self):
        self.write({"state": "cancel"})

    def action_view_bills(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Bills",
            "res_model": "dempsters.bill",
            "view_mode": "list",
            "domain": [("order_id", "=", self.id)],
            "context": {"default_order_id": self.id},
        }
