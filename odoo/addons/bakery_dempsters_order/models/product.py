from odoo import api, fields, models
from odoo.fields import Domain


class ProductTemplate(models.Model):
    """Dempster's catalogue fields, added to the same product records the rest
    of the bakery uses (not a separate catalogue) so that later "bought vs
    sold" reporting can compare the two on one product."""

    _inherit = "product.template"

    # Prefixed with dempsters_ because Odoo's own product already has fields
    # called weight, standard_price and so on.
    dempsters_is_product = fields.Boolean("Dempster's product", index=True)
    dempsters_item_code = fields.Char("Item code", copy=False, index=True,
                                      help="The 6-digit Bimbo/Dempster's product code.")
    dempsters_name_fr = fields.Char("French name")
    dempsters_order_description = fields.Char(
        "Order description",
        help="Dempster's own short name, printed on the order sheet. "
             "If empty, the English name in capitals is printed.")
    dempsters_category = fields.Char("Category", index=True)
    dempsters_pack_size = fields.Char("Pack size")
    dempsters_weight = fields.Char("Listed weight", help="Pack weight as printed on the price list, e.g. 675g.")
    dempsters_tray_count = fields.Integer("Units per tray")
    dempsters_unit_cost = fields.Float("Unit cost", digits="Product Price")
    dempsters_tray_cost = fields.Float("Tray cost", digits="Product Price",
                                       compute="_compute_dempsters_tray_cost")
    dempsters_is_regular = fields.Boolean("Regular item")
    dempsters_regular_sequence = fields.Integer("Regular print order", default=100)

    _dempsters_item_code_uniq = models.Constraint(
        "UNIQUE(dempsters_item_code)",
        "Another product already has this Dempster's item code.",
    )

    @api.depends("dempsters_tray_count", "dempsters_unit_cost")
    def _compute_dempsters_tray_cost(self):
        for product in self:
            product.dempsters_tray_cost = product.dempsters_tray_count * product.dempsters_unit_cost

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # An empty code must be NULL, not '', or two products would clash.
            if "dempsters_item_code" in vals and not (vals["dempsters_item_code"] or "").strip():
                vals["dempsters_item_code"] = False
        return super().create(vals_list)

    def write(self, vals):
        if "dempsters_item_code" in vals and not (vals["dempsters_item_code"] or "").strip():
            vals = dict(vals, dempsters_item_code=False)
        return super().write(vals)


class ProductProduct(models.Model):
    _inherit = "product.product"

    @api.model
    def _search_display_name(self, operator, value):
        domain = super()._search_display_name(operator, value)
        # Let the order screen find a product by typing its item code.
        if operator in ("ilike", "like", "=", "=ilike") and isinstance(value, str) and value:
            return Domain.OR([Domain(domain), Domain("dempsters_item_code", operator, value)])
        return domain

    @api.model
    def name_search(self, name="", domain=None, operator="ilike", limit=100):
        # Odoo's own product name_search only looks at the internal reference,
        # barcode and name, so add the Dempster's item code to what it finds.
        result = super().name_search(name, domain, operator, limit)
        if name and operator in ("ilike", "like", "=", "=ilike"):
            extra = self.search_fetch(
                Domain(domain or Domain.TRUE) & Domain("dempsters_item_code", operator, name),
                ["display_name"], limit=limit)
            seen = {found[0] for found in result}
            result += [(p.id, p.display_name) for p in extra.sudo() if p.id not in seen]
        return result[:limit] if limit else result

    def dempsters_print_description(self):
        """What goes in the PRODUCT DESCRIPTION column of the order sheet."""
        self.ensure_one()
        return self.dempsters_order_description or (self.name or "").upper()
