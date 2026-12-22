# 7. Keep the public demo inside the always-free tier, with two stops

## Context

Decision 6 bounded the demo's cost with an instance cap, a free Gemini key and a budget alert
that only emailed. Some costs were still open: each allowed live request was recorded with a
BigQuery streaming insert, which has no free tier; every deploy left another image in Artifact
Registry, which stores 0.5 GB for free; and nothing stopped spending once usage passed the free
tier. Google Cloud has no instant hard limit on a project's bill.

## Decision

Size every service to Google Cloud's always-free tier: one Cloud Run instance that scales to
zero, INSERT queries instead of streaming inserts, a byte cap on every BigQuery job, at most four
case searches per live request, one image of at most 450 MiB compressed, and two secret versions.
Back the sizing with two stops: a Cloud Run spend cap of about US$0.50 a month at list price,
which pauses the service, and a billing stop that unlinks billing from the project once its cost
after free-tier credits reaches about one US cent, stated in the billing account's own currency
(MX$0.20 for the owner's peso account). This replaces decision 6's two instances and its
email-only budget alert.

## Consequences

- Inside the free tier the demo costs nothing; the README lists each service's limit and what
  keeps the demo inside it.
- When a stop acts the live demo goes offline: until the next month after the spend cap, or until
  the owner links billing again and reruns the setup after the billing stop. The static copy on
  GitHub Pages stays up, because it needs no Google Cloud service.
- One instance serves 20 requests at a time; a larger burst waits or is refused instead of
  starting a second instance.
- Neither stop is instant, because Google reports cost with a delay, so a deliberate flood could
  still leave a charge of a few cents.
- The free-tier limits are shared by every project on the billing account, so other free-tier
  use leaves less for the demo.
- Cloud Run's free outbound allowance covers North America only, so visits from another continent
  are billed from the first byte. The first deployment set the stop to 0.01 in a peso account,
  about US$0.0005, and a few such visits unlinked billing; the stop is now an amount in the
  account's currency that equals about one US cent.
