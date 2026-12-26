# Dellivery NDR Rescue · pilot decisions

## Who needs what

Ritu owns last-mile performance for 2,000 brands. About 18% of COD shipments fail first attempt. Fatima's 40 desk agents call from a spreadsheet, reach about 35%, and often lose the race against returns. Customers need a clear way to correct a failure. Couriers need one accurate next instruction. A return costs the brand ₹150–200, and a second booking can penalize the courier.

## Decisions from the call and brief

- Offer chat within 30 minutes of failure. Support English, Roman Hindi, Hindi and Tamil. One reminder for silence, then hand over. End abuse politely. STOP requires TMS opt-out and silence.
- Ask before changing a shipment. Confirm refusals even when the driver recorded one. Collect house number, landmark and serviceable pincode. Offer morning, afternoon or evening today through IST +3, excluding Sunday. TMS owns prepaid links. No incentives or refunds.
- Karan prefers polling because callbacks drop. Use the same idempotency key for a retry. Give the desk control and an audit history. Keep personal details out of AI logs.
- Pilot simulation uses linked web chat, a single desk credential and sandbox writes. Voice, WhatsApp delivery receipts, payment collection and courier dispatch are outside this build.

Polling covers dropped callbacks at the cost of scan latency. Local rules handle named slots and confirmation. An optional Groq classifier can interpret short delivery phrases from a restricted vocabulary. Keep addresses and payment details local and validate suggestions before asking for consent. Escalate unsupported requests to the desk. One app instance keeps the request budget and case locks coordinated. A larger rollout needs shared coordination across replicas.

## Week one and four-week targets

Use distinct COD shipments on pilot brands by first failed attempt week. Compare matched brands, lanes and weekdays with the same baseline definition. At day 14 report confirmed return-to-origin shipments / all first-failure shipments, target below 24% from 31%. Separately track fleet RTO / all dispatched COD and confirm which baseline Ritu used. Re-attempt success = delivered on first re-attempt within seven days / shipments with a scheduled first re-attempt, target above 70%. Keep unresolved shipments in mature denominators and report open counts. Show younger cohorts separately. Require carrier scans for delivery or actual return.

Track failure-to-opening within 30 minutes, replies / contacted, median ingestion-to-verified-outcome under two hours and pending age. Audit incorrect updates / verified writes against confirmations, duplicate bookings, opt-outs / contacted and takeovers / contacted daily. Review every wrong booking immediately. Finance wants under ₹10 per rescue. Divide total outreach, hosting and staff costs by verified rebookings for now, then by incremental deliveries against control. Freight avoided depends on actual incremental deliveries.

## Assumptions and questions

Assume the city stays fixed, one reminder interval of further silence warrants review, and a corrected address can precede a separately confirmed slot. Confirm city changes, elapsed same-day slot cutoffs, language defaults, consent across future AWBs, idempotency retention, reversal authority and data deletion schedule. Ask for delivery scans, brand policies and channel pricing. Monitor page drift, throttling, silent customers, ambiguous corrections and stale confirmations. A scheduled slot alone gives no delivery proof.
