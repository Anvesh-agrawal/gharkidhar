# What comes after the prototype

What we'd build next, in order, and how. Nothing here is built. Each item says what's in the prototype today so nobody over-claims.

## Next 3 months: a pilot with one platform

| What | How | Today |
|---|---|---|
| **Real riders, real streets** | 20 homes around one Mumbai station, one restaurant or pharmacy that runs its own riders. Measure calls per delivery and minutes from "near" to "at the door", before and after. | Tested with typed and generated speech only. Pilot numbers are targets, not results. |
| **Server-to-server API** | The four calls in `docs/INTEGRATION.md` behind the platform's auth (OAuth client credentials), with webhooks for "rider asked", "arrived", "handoff". | Working through demo endpoints and embedded views. |
| **Masked call handoff** | "Contact customer" opens the platform's own masked calling with the reason ("rider can't find Shiv Mandir"). | Labelled "demo"; no call is placed. |
| **Ask at the moment of pain** | Right after a delivery where the rider called, the platform asks: "Save what you just told the rider?" One tap opens recording. | The customer view works; the trigger is the platform's. |

## Next 6 months: cover more of the real problem

| What | How | Today |
|---|---|---|
| **Bike vs on foot** | A step can be for bikes (flyover) or on foot (foot over-bridge); the rider's vehicle comes from the platform. The resolver already picks between a step and its alternate. | One route for everyone. |
| **One-way lanes and timed gates** | Extends the night-closing hours to "one way, this direction" and day-of-week hours. | Night hours on any step (F-46). |
| **Several addresses, family editing** | Directions belong to the address, so a family member with the address can edit; the platform decides who. | One owner link per address. |
| **More languages** | Tamil, Telugu, Kannada, Bengali, Gujarati: the same three-language pattern (Roman-script steps the customer said, translated once at save, names kept). Rules for the most common phrasings per language, the model for the rest. | Hindi, Marathi, English. |

## Data and consent (India's DPDP Act, 2023)

- **Purpose:** directions are collected only to deliver to that address. Shown in the customer view today; a platform shows it at consent.
- **Consent:** asked before the first recording, in the customer's language; recorded with the time and version.
- **Retention:** recordings are never stored (today). Saved directions stay until the customer deletes them; a platform can set an expiry for addresses with no orders (proposed: 12 months).
- **Delete on request:** "Delete saved directions" removes the steps and photos at once (today); riders lose access immediately.
- **Rider access** ends at delivery or reassignment (today, F-44). The customer sees landmark names only, never the rider's GPS (today).

## What we'd measure in the pilot

- Calls from rider to customer per delivery (main number).
- Time from the rider's first question to "pahunch gaya".
- Wrong directions given (must stay 0; every rider "this is wrong" is reviewed).
- Cost per delivery at real volume (`docs/COSTS.md` has the estimate method).
- How many customers record when asked right after a confusing delivery.
