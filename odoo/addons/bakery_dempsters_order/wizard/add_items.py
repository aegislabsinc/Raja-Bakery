from odoo import api, fields, models


class DempstersAddItems(models.TransientModel):
    """Pick extra items (not the usual ones) to add to an order."""

    _name = "dempsters.add.items"
    _description = "Add other items to a Dempster's order"

    order_id = fields.Many2one("dempsters.order", required=True, ondelete="cascade")
    available_product_ids = fields.Many2many(
        "product.product", compute="_compute_available", string="Items not on the order")
    product_ids = fields.Many2many("product.product", string="Items to add")

    @api.depends("order_id.line_ids.product_id")
    def _compute_available(self):
        Product = self.env["product.product"]
        for wizard in self:
            on_order = wizard.order_id.line_ids.product_id
            wizard.available_product_ids = Product.search(
                [("dempsters_is_product", "=", True), ("id", "not in", on_order.ids)])

    def action_add(self):
        self.ensure_one()
        order = self.order_id
        on_order = order.line_ids.product_id
        position = max(order.line_ids.mapped("sequence") or [0])
        values = []
        for product in self.product_ids - on_order:
            position += 10
            values.append({"order_id": order.id, "sequence": position, "product_id": product.id,
                           "quantity": 0, "previous_quantity": 0})
        self.env["dempsters.order.line"].create(values)
        return {"type": "ir.actions.act_window_close"}
