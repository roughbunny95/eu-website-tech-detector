# Website Tech Stack Detector: EU Payments, Shops & Cookie Consent

See what any website is built with, **with a focus on European online shops**: which shop platform it runs on, which payment methods it offers (including the local ones that generic detectors miss), which trackers it loads, and whether a cookie consent tool is in place.

Paste a list of domains. You get one clean row per website.

## What it detects

**170+ technologies**, including:

| Area | Examples |
|---|---|
| Shop platforms | Shopify, WooCommerce, Magento, **PrestaShop, Shopware, JTL-Shop, Gambio, OXID, plentymarkets, Shoptet, IdoSell, Lightspeed, Storeden**, BigCommerce, Salesforce Commerce Cloud, Wix, Squarespace, Webflow |
| CMS | WordPress, Drupal, Joomla, **TYPO3, Contao**, Ghost, Craft CMS, HubSpot CMS |
| Payments (32) | Stripe, PayPal, Adyen, **Klarna, Mollie, iDEAL, Satispay, Nexi XPay, Scalapay, Alma, PayPlug, Oney, Unzer, Viva Wallet, Redsys, Bizum, MB WAY, Bancontact, Przelewy24, BLIK, PayU, Trustly, Vipps MobilePay, TWINT, HeyLight**, Amazon Pay, Clearpay… |
| Consent tools (22) | Cookiebot, OneTrust, **iubenda, Usercentrics, Didomi, Axeptio, Borlabs, consentmanager, Klaro**, CookieYes, Complianz, Quantcast… |
| Analytics & ads | Google Analytics, Tag Manager, Google Ads, Meta Pixel, TikTok, LinkedIn, Pinterest, Microsoft Ads, Criteo, Hotjar, Clarity, Matomo, Piwik PRO, Plausible… |
| Marketing | Klaviyo, Mailchimp, Brevo, ActiveCampaign, MailerLite, Omnisend, HubSpot |
| Chat & reviews | Intercom, Zendesk, Tawk.to, Crisp, Tidio, Smartsupp, WhatsApp · Trustpilot, **Trusted Shops, Feedaty, eKomi**, Judge.me, Yotpo |
| Infrastructure | Cloudflare, Fastly, Akamai, CloudFront, Vercel, Netlify, Nginx, Apache, LiteSpeed, Next.js, Nuxt, PHP… |

Payment methods are often shown only on the shipping/payment or FAQ page, so by default the Actor also scans **up to 2 extra pages** of each site whose links mention payments, shipping, FAQ or cart, in 10+ European languages. You still pay per website, not per page.

## Privacy and legal signals (free, in every row)

- Consent tool found, IAB TCF API, Google Consent Mode
- Trackers found, and which of their script tags would run **without consent blocking**
- `possibleTrackingBeforeConsent`: trackers present and no consent tool found
- Tracking cookies set by the server on the first visit
- Google Fonts loaded from Google's servers, YouTube embeds without privacy mode
- Links to privacy policy, cookie policy, legal notice (Impressum, note legali, mentions légales…) and terms
- Company social profiles (Facebook, Instagram, LinkedIn, X, YouTube, TikTok, Pinterest)

These are technical signals from the page source, useful for screening many sites. They are not a legal assessment.

## Who uses it

- **Agencies and freelancers** looking for shops on a given platform (e.g. all Shopware shops on your list) or without a consent tool
- **Payment and fintech sales teams** checking which shops already offer Klarna, Satispay or Scalapay, and which don't
- **App and plugin vendors** building lead lists by platform
- **Market research** on adoption of EU payment methods and consent tools

## Output example

```json
{
  "domain": "bottegarossi.it",
  "ok": true,
  "ecommercePlatform": "WooCommerce",
  "cms": "WordPress",
  "paymentProviders": ["Scalapay", "Stripe", "Klarna", "Nexi XPay", "PayPal", "Satispay"],
  "euPaymentProviders": ["Scalapay", "Klarna", "Nexi XPay", "Satispay"],
  "consentPlatforms": ["iubenda"],
  "analytics": ["Google Analytics"],
  "cdn": ["Cloudflare"],
  "privacy": {
    "hasConsentPlatform": true,
    "googleConsentMode": true,
    "trackerTagsWithoutConsentBlocking": [],
    "possibleTrackingBeforeConsent": false,
    "googleFontsLoadedFromGoogle": true
  },
  "legal": {"privacyPolicyUrl": "https://www.iubenda.com/privacy-policy/…", "termsUrl": "https://www.bottegarossi.it/termini-e-condizioni/"},
  "socialProfiles": {"instagram": "https://www.instagram.com/bottega.rossi"},
  "technologies": [
    {"name": "WooCommerce", "category": "Ecommerce", "version": "9.4.2", "confidence": "high",
     "evidence": ["meta-generator:WordPress 6.7.1 | WooCommerce 9.4.2"], "foundOn": ["https://www.bottegarossi.it/"]}
  ]
}
```

`confidence` is `high` when the technology was seen in a script URL, header, cookie or generator tag, and `medium` when only its name appears in the page (e.g. a "Pay with Satispay" logo in the footer).

## Pricing

**$3 per 1,000 websites** ($0.003 per website), plus a tiny start fee per run. **Websites that can't be reached or are blocked are free.** You can set a spending limit for each run; the Actor stops cleanly when it's reached.

## Good to know

- Fast and cheap: pages are read without a browser. Technologies that are loaded only by JavaScript after the page opens, or only at checkout, may not be found.
- Some sites block automated visits. Those rows come back with `ok: false` and an error, and are not charged. Turning on a proxy can help.
- Only public pages are read; no login, no form submission, no personal data collected.

## Feedback

Missing a technology or a local payment method from your country? Open an issue on the Issues tab and it will usually be added within a few days.
