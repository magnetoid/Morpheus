# Customs details and parcel sizes (R7b, gap row F7), v0.226.0

Today every carrier is told a parcel is 10 x 10 x 10 cm (or 6 x 4 x 2 in), no label carries a customs
declaration, and live carrier rates never appear: the quote reads the buyer's address from
`cart.metadata['shipping_address']`, which nothing writes.

| Part | Where | Linda |
|---|---|---|
| Size, country of origin, HS code | `catalog.Product.length/width/height/size_unit/origin_country/hs_code`; `ProductVariant.length/width/height` override the product's, in its unit | `catalog.create_product` / `catalog.update_product`; CSV columns |
| One reading of typed values | `catalog/shipping_details.py` (form, service, CSV) | |
| Parcel size | `shipping/parcels.py`, used by quotes and labels; `default_parcel_*` settings | `settings.set` |
| Customs declaration | `shipping/customs.py`: Shippo inside the shipment, EasyPost as a `customs_infos` record first | `shipping.customs_details` (read) |
| Live rates work | the address travels with the quote; answers kept an hour; another currency is converted or left out | |
| Order page "Customs" panel | for an order that crosses a customs border, carrier or not | |
| Import-charges notice at checkout | slot `checkout_rates_extra`, setting `import_charges_notice` (off) | `settings.set` |

Decisions:
- Columns beside `weight`, not metafields (the November note): a variant needs its own size, and weight
  already lives there. Origin and HS code are the product's only.
- Parcel size is an estimate: units stacked flat, in two piles when the stack gets tall. A product with no
  size adds none; the store's default box is then the least the parcel measures. With no size and no
  default, each carrier gets what it got before.
- A customs border is a change of country outside one customs area (EU with Monaco, CH+LI, GB+IM, US+PR),
  plus the Canary Islands, Ceuta and Melilla, Büsingen, Heligoland and Livigno by postcode.
- Such a label needs who signs, and each product's country of origin. Missing ones are refused before the
  carrier is asked, naming the products. A missing HS code is shown, not refused: not every post needs it.
- The signer is the merchant's alone (`x-agent-writable: false`): it certifies the declaration.
- Declared value is the price on the order line; a line that cost nothing declares the product's price.
- No duty is calculated, and the label says nothing about who pays it.
