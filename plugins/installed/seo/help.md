---
summary: Manages titles, descriptions, structured data, sitemaps, redirects, 404s, and what AI crawlers can read.
---

## What it's for
SEO controls how products, categories and journal posts show up in search results and AI answers: titles and descriptions, structured data, the sitemap, redirects, a 404 monitor and which AI crawlers may read the store.

## Set it up
Fill in your organisation name, social profile links and search-engine verification codes, and choose the [](field:seo.organization_type) on [SEO](page:settings). Turn on [](field:seo.book_structured_data) if you sell books, and choose there which AI crawlers may read your pages. While preparing the store, turn on [](field:seo.hide_until_launch) to keep every page out of search and AI crawlers (shoppers still browse it), and switch it off on launch day. For Google's own numbers, paste a Search Console service-account key into [](field:seo.search_console_key); [Search performance](page:search-performance) lists the steps.

## Common tasks
- Fix titles and descriptions in bulk from [Bulk meta](page:bulk-meta), or one product at a time
- Re-run the [Audit](page:audit) to see which products score low
- Run the site scan on [Overview](page:overview): it reads every sitemap page and flags wrong prices or stock, broken images, links to missing pages, redirected links, canonicals that lead nowhere, wrong share-image sizes, pages nothing links to, and environmental claims EU law bans
- Turn a 404 into a redirect, or dismiss it, from [404s](page:not-found)
- Add or edit a [redirect](page:redirects), or import a CSV file
- Check, rebuild or re-ping the [Sitemap](page:sitemap)
- Track a [keyword](page:keywords)'s Google position, clicks and impressions
- See which searches bring visitors from Google, and its quick wins, on [Search performance](page:search-performance)
- Write one title or description pattern on [Templates](page:templates) for every product
- Add a FAQ, recipe, video or course with Structured data in the SEO card (changing them needs SEO edit permission); the [Structured data](page:schema) page lists blocks Google no longer shows

## Good to know
A title you typed always wins over a generated one, and clearing a box in the SEO card removes the value. The card refuses a canonical that leads to no page. An empty organisation name, logo or e-mail falls back to your general store settings. Linda reads your SEO details, the last site scan, the quick wins, your [Index rules](page:rules) and title patterns freely; any change, or a new scan (one per ten minutes), needs your go-ahead.

Files for AI crawlers list only categories with products and quote only approved reviews. A photo an AI made stays marked in its copies and structured data. The speed card shows real shoppers' page speed over 28 days.

Environmental claims are only reported; turn off [](field:seo.claims_check) to skip them.
