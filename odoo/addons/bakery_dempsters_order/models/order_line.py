from odoo import api, fields, models


class DempstersOrderLine(models.Model):
    _name = "dempsters.order.line"
    _description = "Dempster's order line"
    _order = "sequence, id"

    order_id = fields.Many2one("dempsters.order", required=True, ondelete="cascade", index=True)
    sequence = fields.Integer(default=100)
    product_id = fields.Many2one(
        "product.product", "Product", required=True,
        domain="[('dempsters_is_product', '=', True)]")
    item_code = fields.Char(related="product_id.dempsters_item_code", string="Item code")
    description = fields.Char(compute="_compute_description", store=True, readonly=False)
    quantity = fields.Integer("Units", help="Units, not trays. 0 means crossed out: not printed.")
    previous_quantity = fields.Integer("Last time", readonly=True)
    changed = fields.Boolean(compute="_compute_changed")
    tray_count = fields.Integer(related="product_id.dempsters_tray_count", string="Per tray")
    trays = fields.Float(compute="_compute_trays", store=True, digits=(16, 2))
    tray_warning = fields.Boolean("Not whole trays", compute="_compute_trays", store=True)
    # A copy of the price taken when the line is made, so a later price-list
    # update never rewrites an old order.
    unit_cost = fields.Float(compute="_compute_unit_cost", store=True, readonly=False,
                             digits="Product Price")
    subtotal = fields.Float(compute="_compute_subtotal", store=True, digits="Product Price")

    @api.depends("product_id")
    def _compute_description(self):
        for line in self:
            line.description = line.product_id.dempsters_print_description() if line.product_id else False

    @api.depends("quantity", "previous_quantity")
    def _compute_changed(self):
        for line in self:
            line.changed = line.quantity != line.previous_quantity

    @api.depends("quantity", "product_id.dempsters_tray_count")
    def _compute_trays(self):
        for line in self:
            per_tray = line.product_id.dempsters_tray_count
            line.trays = line.quantity / per_tray if per_tray else 0.0
            # Only a soft warning: the price list's tray count can be wrong.
            line.tray_warning = bool(per_tray and line.quantity and line.quantity % per_tray)

    @api.depends("product_id")
    def _compute_unit_cost(self):
        for line in self:
            line.unit_cost = line.product_id.dempsters_unit_cost

    @api.depends("quantity", "unit_cost")
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.quantity * line.unit_cost
