# Plugging GharKidhar into a delivery app

One page for a platform team (food delivery, quick commerce, pharmacy, a restaurant's own riders). GharKidhar is a feature inside the platform's customer and rider apps, not a separate app. The demo's host page ("Dabba Express") plays the platform.

**Today's prototype vs a real integration.** The four calls below are what a platform needs. The prototype has each of them working, but some only through demo endpoints (marked *demo*). A production version would expose the same behaviour as a server-to-server API with the platform's own auth.

## The idea in one line

Directions belong to the **address**, not the order. The customer records them once; every rider assigned to an order for that address gets them, in the rider's language, until the order is delivered or reassigned.

## 1. Attach directions to an address (customer app)

The platform opens the GharKidhar customer view for one of the customer's saved addresses, inside its own app (a web view).

| | Prototype |
|---|---|
| Open | `/embed/customer#aid=<address id>&t=<owner token>` |
| Credential | The owner token is scoped to that one address. It's in the URL fragment, so it never reaches server logs or Referer headers. |
| What the customer does | Records once, checks each step, fixes a detail by voice ("teesra nahi, chautha ghar"), saves. Steps that cross or walk on railway tracks can't be saved. |
| What's stored | The words and steps, never the recording. Photos lose their location data. |

The platform creates the address id and owner token when the customer adds the address (prototype: seeded per demo).

## 2. Assign a rider → a rider link

When the platform assigns a rider to an order for that address, it opens the rider view in its rider app.

| | Prototype |
|---|---|
| Open | `/embed/rider#oid=<order id>&t=<rider token>` |
| Credential | The rider token is scoped to that one order. |
| What the rider gets | The confirmed steps only (never the customer's raw words), the map card, the places tray, voice in Hindi, Marathi or English. Works offline at the station once loaded. |

## 3. End access: delivered, reassigned, new delivery

| Event | Prototype (*demo*) | Effect |
|---|---|---|
| Delivered | `POST /api/gk/demo/orders/<GK-number>` `{"action":"delivered"}`, with the demo's own cookie (the prototype takes the display number like GK-2077, not the internal order id) | The rider link returns 410 everywhere; the rider's screen clears the route, name and address. |
| Reassigned | `{"action":"reassign"}` | New rider token; the old link returns 410 with "given to another rider". |
| New delivery | `{"action":"reopen"}` | A new link for a new delivery to the same address. |

In production this is a server-to-server call from the platform's order service, using the platform's own order id.

## 4. Events the platform can show

| Event | Prototype | Platform use |
|---|---|---|
| Rider's confirmed place | `GET /api/gk/addresses/<aid>/live` (owner token) | "Rider is at Amul" on the customer's tracking screen. Landmark names only, never GPS. |
| Rider asked the customer | The customer's inbox (`address.inbox`) | Notify the customer: "Your rider asked about Big Bazaar." Their answer becomes a draft step; only their Save publishes it. |
| Rider wants the customer | `POST /api/gk/orders/<oid>/handoff` | Start the platform's masked call (the prototype labels this "demo", it has no calling). |
| Arrived | Rider says "pahunch gaya"; counted in metrics | Prompt the rider to mark delivered. |
| Why a reply was given | `GET /api/gk/demo/last-turn` (*demo*) | Support tooling: heard → understood → decided. |

## What the platform never has to trust

- **The AI can't give a direction.** It only fills fields (which saved place, said "not", going to, blocked). Code checks every place against this order and picks a step the customer confirmed, or asks.
- **Riders' words never change a route.** They become a question for the customer.
- **Each credential is scoped** to one address or one order, compared in constant time, and rate limited.
- **Paid services have daily caps** per demo and in total; when a cap is reached, the app falls back to rules, text and typing.

## Cost

See `docs/COSTS.md`. Voice for a saved step is made once and cached, so repeat trips to the same address mostly reuse it.
