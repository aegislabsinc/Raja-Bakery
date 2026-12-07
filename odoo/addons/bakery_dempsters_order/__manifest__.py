{
    "name": "Dempster's Ordering",
    "summary": "Build the weekly Dempster's pick-up order from the last one, save it as a PDF, and track what gets billed.",
    "version": "19.0.1.1.0",
    "category": "Inventory",
    "author": "Raja Bakery",
    "license": "LGPL-3",
    "depends": ["product", "mail", "bakery_invoice_import"],
    "data": [
        "security/ir.model.access.csv",
        "data/products.xml",
        "report/order_report.xml",
        "views/product_views.xml",
        "views/order_views.xml",
        "views/bill_views.xml",
        "wizard/price_list_import_views.xml",
        "wizard/add_items_views.xml",
        "views/menus.xml",
    ],
    # Loaded only on a first install (noupdate): the 70 products on the
    # current price list, with the 12 regular items marked.
    "application": False,
}
