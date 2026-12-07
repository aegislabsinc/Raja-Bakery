from odoo import SUPERUSER_ID, api

# Items on Raja's old invoice product list that Dempster's also makes: they
# become "usual items" so every new order lists them without searching.
EXTRA_USUAL_ITEMS = ["920946", "118129", "118131", "122009", "122002"]


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    templates = env["product.template"].search([("dempsters_item_code", "in", EXTRA_USUAL_ITEMS)])
    for number, code in enumerate(EXTRA_USUAL_ITEMS):
        template = templates.filtered(lambda t: t.dempsters_item_code == code)
        if template and not template.dempsters_is_regular:
            template.write({"dempsters_is_regular": True, "dempsters_regular_sequence": 130 + 10 * number})
