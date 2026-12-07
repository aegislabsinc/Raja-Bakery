# Dempster's Ordering (`bakery_dempsters_order`)

Builds the weekly order for Dempster's, the same way the owner does it on paper:
start from the last order and only change what's different. Sits inside the
existing **Bakery Invoices** app, under the **Dempster's** menu.

## What it does

- **New Order** opens the order for the next pick-up day (Monday, Tuesday,
  Thursday or Friday, whichever comes first after today). It always lists the
  17 **usual items** (Raja's 12 from the current sheet, plus 5 more matched from
  the old invoice product list), with last order's quantities already filled
  in, so only the changes need typing. Changed quantities show in bold. A
  quantity of 0 means "crossed out" and is left off the sheet. Anything else
  that was ordered last time carries over too.
- **Add other items** opens a readable list of the other Dempster's products
  (search by code or name); tick what you want and they are added at 0.
- **Download PDF** makes the order sheet. There is no email button: the sheet is
  saved as a PDF and the order itself stays saved in Odoo.
- **Mark as Ordered** just records that the order went to Dempster's (and when).
  Nothing is locked, and **Back to Draft** undoes it.
- **Bills** holds the lines from Dempster's statements. Each bill is for
  one order: pick it, or it fills itself in when the bill's Reference Number
  equals the order's Dempster's order #. One order can have several bills. The order shows billed against estimated.
- **Configuration > Import Price List** reads a new Bimbo price list (.xlsx).
  It adds new products, updates names and costs, and lists every price change.
  It never overwrites a product's order description, "regular item" flag or
  print order.

## Decisions worth knowing

- **Same product records as the rest of the bakery.** The Dempster's fields are
  added to Odoo's normal products (`product.template`), so a later "bought vs
  sold" report can compare one product on both sides. The 70 Dempster's
  products are marked *not sellable*, so the invoice scanner (which matches
  sellable products by name) never picks one of them by mistake.
- **Quantities are units, not trays.** A line that isn't a whole number of
  trays only gets a yellow warning, never a block. The price list's tray count
  for 121917 (6) looks wrong, because 200 buns is the usual order.
- **Each line keeps the price it had when the line was made**, so importing a
  new price list never changes an old order's estimate.
- **No PO #.** Raja doesn't number its orders, so an order is just its pick-up
  day (shown as "Friday Dec 11, 2026"). Two orders that aren't cancelled can't
  share a pick-up day.

## Not built yet

- Reading the owner's marked-up photo automatically (v2).
- Reading Dempster's statement PDFs automatically (bills are typed in).
- Sending the order by email from Odoo (dropped on purpose: the client's Odoo
  has no email login, so the PDF is downloaded and sent outside Odoo).
- The 5 newest usual items print their long catalogue name on the sheet, since
  Raja's sheet has no short name for them yet (Configuration > Products can
  fill in an order description).
- Open question for the client: does the sheet need a date.

## Tests

`odoo -d <scratch db> -i bakery_dempsters_order --test-enable --test-tags /bakery_dempsters_order --stop-after-init --no-http`
