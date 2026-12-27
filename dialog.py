"""Pure dialogue decisions. Only the service can execute a confirmed plan."""

import re
from datetime import date, datetime, timedelta
from typing import Literal, TypedDict
from zoneinfo import ZoneInfo

Action = Literal["address", "reattempt", "payment-mode", "rto", "opt-out"]
LANGUAGES = ["en", "hinglish", "hi", "ta"]
STEPS = {"address", "reattempt", "payment-mode", "rto"}


class Step(TypedDict):
    action: Action
    body: dict


def today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def allowed(day):
    return today() <= day <= today() + timedelta(days=3) and day.weekday() != 6


COPY = {
    "friendly": "Hi!|Namaste!|नमस्ते!|வணக்கம்!",
    "formal": "Dear customer,|Adarniya grahak,|आदरणीय ग्राहक,|மதிப்பிற்குரிய வாடிக்கையாளரே,",
    "review": "The delivery desk will help with this request.|Delivery team ismein madad karegi.|डिलीवरी टीम मदद करेगी।|விநியோகக் குழு உதவும்.",
    "returned": "Return to sender confirmed.|Parcel wapas bhejna confirm ho gaya.|वापसी की पुष्टि हुई।|திருப்பி அனுப்புவது உறுதியானது.",
    "addressDone": "Address updated|Pata update ho gaya|पता अपडेट हुआ|முகவரி மாற்றப்பட்டது",
    "booked": "Delivery scheduled|Delivery book ho gayi|डिलीवरी तय हुई|விநியோகம் பதிவு செய்யப்பட்டது",
    "intro": "We missed your delivery.|Aapki delivery nahi ho paayi.|आपकी डिलीवरी नहीं हो पाई।|உங்கள் பார்சலை வழங்க முடியவில்லை.",
    "call": "We couldn't reach you.|Aapse baat nahi ho paayi.|आपसे संपर्क नहीं हो पाया।|உங்களைத் தொடர்பு கொள்ள முடியவில்லை.",
    "address": "Please share house no., street, landmark and six-digit pincode.|House no., gali, landmark aur 6 digit ka pincode bhejiye.|मकान नंबर, गली, पास की पहचान और छह अंक का पिनकोड भेजें।|வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம், ஆறு இலக்க அஞ்சல் குறியீடு அனுப்பவும்.",
    "refused": "The courier recorded a refusal. Do you want delivery or return?|Courier ne refusal likha. Delivery chahiye ya wapas bhejein?|कूरियर ने मना करने की सूचना दी। डिलीवरी चाहिए या वापस भेजें?|வாங்க மறுத்ததாக பதிவு உள்ளது. வேண்டுமா அல்லது திருப்பி அனுப்பவா?",
    "unknown": "The courier says you didn't order this. Should we return it?|Courier ke mutabik order aapka nahi hai. Wapas bhejein?|कूरियर के अनुसार आपने ऑर्डर नहीं किया। वापस भेजें?|நீங்கள் ஆர்டர் செய்யவில்லை என பதிவு உள்ளது. திருப்பி அனுப்பவா?",
    "cash": "Cash wasn't ready. Switch to online payment or choose a new slot?|Cash ready nahi tha. Online pay karna hai ya naya slot chahiye?|नकद नहीं था। ऑनलाइन भुगतान या नया समय चाहिए?|பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்தவா அல்லது நேரம் மாற்றவா?",
    "later": "You requested a later delivery.|Aapne baad mein delivery maangi thi.|आपने बाद में डिलीवरी मांगी थी।|பிறகு வழங்கச் சொன்னீர்கள்.",
    "slot": "Choose a date and morning, afternoon or evening. Today through +3 days IST, except Sunday.|Aaj se 3 din tak date aur subah, dopahar ya shaam batayein. Sunday band hai.|आज से तीन दिन तक तारीख और सुबह, दोपहर या शाम चुनें। रविवार बंद है।|இன்று முதல் மூன்று நாட்களுக்குள் தேதி, காலை, மதியம் அல்லது மாலை தேர்வு செய்யவும். ஞாயிறு விடுமுறை.",
    "askTime": "For {date}, would morning, afternoon or evening work?|{date} ko subah, dopahar ya shaam theek rahega?|{date} को सुबह, दोपहर या शाम में से कौन सा समय ठीक रहेगा?|{date} அன்று காலை, மதியம் அல்லது மாலை எது வசதியாக இருக்கும்?",
    "askDate": "Which date works for delivery in the {slot}? Choose today or the next three days, except Sunday.|{slot} ke liye kaunsi date theek hai? Aaj se 3 din tak, Sunday chhodkar.|{slot} के लिए कौन सी तारीख ठीक रहेगी? आज से तीन दिन तक, रविवार छोड़कर।|{slot} விநியோகத்திற்கு எந்தத் தேதி வசதியாக இருக்கும்? இன்று முதல் மூன்று நாட்களுக்குள், ஞாயிறு தவிர.",
    "clarifyTime": "I’m unsure when you’ll be free.|Aap kab free honge, samajh nahi aaya.|आप कब खाली होंगे, यह साफ़ नहीं है।|எப்போது உங்களுக்கு வசதி என்று புரியவில்லை.",
    "pin": "Invalid pincode. Send six digits.|Pincode galat hai. 6 digit bhejiye.|गलत पिनकोड। छह अंक भेजें।|அஞ்சல் குறியீடு தவறு. ஆறு இலக்கங்கள் அனுப்பவும்.",
    "area": "We don't serve this pincode. Please correct it.|Yahan delivery nahi hai. Dusra pincode bhejiye.|यहाँ सेवा उपलब्ध नहीं है। पिनकोड सुधारें।|இங்கு சேவை இல்லை. வேறு அஞ்சல் குறியீடு தரவும்.",
    "check": "I couldn't verify serviceability. Please resend the pincode.|Pincode check nahi hua. Dobara bhejiye.|जाँच नहीं हुई। फिर पिनकोड भेजें।|சரிபார்க்க முடியவில்லை. மீண்டும் அனுப்பவும்.",
    "confirm": "Reply YES to confirm or send a correction.|Confirm ke liye haan likhiye ya badlav bhejiye.|पुष्टि के लिए हाँ लिखें या सुधार भेजें।|உறுதி செய்ய ஆம் என்று எழுதவும் அல்லது திருத்தம் அனுப்பவும்.",
    "addressLabel": "Change address to|Naya address|नया पता|புதிய முகவரி",
    "reattempt": "Schedule delivery|Delivery book karein|डिलीवरी तय करें|விநியோகம் பதிவு செய்ய",
    "rto": "Return this parcel to sender?|Parcel wapas bhejein?|पार्सल वापस भेजें?|பார்சலை திருப்பி அனுப்பவா?",
    "payment-mode": "Request online payment through the carrier?|Courier se online payment mangayein?|कूरियर से ऑनलाइन भुगतान का अनुरोध करें?|ஆன்லைன் கட்டணம் கோரவா?",
    "paid": "Online payment requested. Payment pending.|Online request bheji. Payment baaki hai.|अनुरोध भेजा। भुगतान बाकी है।|கோரிக்கை அனுப்பப்பட்டது. கட்டணம் நிலுவையில் உள்ளது.",
    "fail": "I couldn't verify the change. The desk will review.|Update verify nahi hua. Team check karegi.|बदलाव की पुष्टि नहीं हुई। टीम जाँच करेगी।|மாற்றம் உறுதியாகவில்லை. குழு சரிபார்க்கும்.",
    "close": "We'll end here. Contact the delivery desk for help.|Yahin rukte hain. Help ke liye delivery team se baat karein.|यहीं रुकते हैं। मदद के लिए टीम से संपर्क करें।|இத்துடன் முடிக்கிறோம். உதவிக்கு விநியோகக் குழுவை அணுகவும்.",
    "policy": "I can't offer discounts or refunds. Delivery or return?|Discount ya refund nahi de sakte. Delivery ya return?|छूट या रिफंड नहीं दे सकते। डिलीवरी या वापसी?|தள்ளுபடி அல்லது பணத்தைத் திருப்பித் தர முடியாது. விநியோகமா அல்லது திருப்பி அனுப்பவா?",
    "redirect": "I can help with delivery, address, payment or return. Which one?|Delivery, pata, payment ya return mein kya help chahiye?|डिलीवरी, पता, भुगतान या वापसी में क्या मदद चाहिए?|விநியோகம், முகவரி, கட்டணம் அல்லது திருப்பி அனுப்புவதில் எது வேண்டும்?",
    "remind": "Still need help with this parcel?|Parcel mein abhi bhi help chahiye?|पार्सल के लिए मदद चाहिए?|பார்சலுக்கு உதவி வேண்டுமா?",
    "morning": "morning|subah|सुबह|காலை",
    "afternoon": "afternoon|dopahar|दोपहर|மதியம்",
    "evening": "evening|shaam|शाम|மாலை",
}


def say(c, key):
    return COPY[key].split("|")[LANGUAGES.index(c["lang"])]


def opening(c):
    tone = c.get("tone", "standard")
    greeting = "" if tone == "standard" else say(c, tone) + " "
    return greeting + reason_prompt(c)


def reason_prompt(c):
    reason = c["reason"]
    allowed = c.get("allowed", STEPS)
    if reason == "ADDRESS_ISSUE" and "address" not in allowed:
        return say(c, "review")
    if reason == "COD_NOT_READY":
        if "payment-mode" not in allowed:
            return say(c, "slot" if "reattempt" in allowed else "review")
        return say(c, "cash" if "reattempt" in allowed else "payment-mode")
    if (
        "REFUSED" in reason or "NOT_ORDER" in reason or c.get("denied")
    ) and "rto" not in allowed:
        return say(c, "slot" if "reattempt" in allowed else "review")
    if reason == "ADDRESS_ISSUE":
        return say(c, "intro") + " " + say(c, "address")
    if "NOT_ORDER" in reason or c.get("denied"):
        return say(c, "unknown")
    if "REFUSED" in reason:
        return say(c, "refused" if "reattempt" in allowed else "rto")
    if "reattempt" not in allowed:
        return say(c, "review")
    lead = "later" if "FUTURE" in reason else "call"
    return say(c, lead) + " " + say(c, "slot")


# Only repair common scheduling shorthand. Consent and STOP use the original input.
ALIASES = {
    "tmrw": "tomorrow",
    "tmr": "tomorrow",
    "tomorow": "tomorrow",
    "tommorow": "tomorrow",
    "tommorrow": "tomorrow",
    "mrng": "morning",
    "mrning": "morning",
    "mornin": "morning",
    "evng": "evening",
    "evning": "evening",
    "aftnoon": "afternoon",
    "kl": "kal",
    "prso": "parso",
    "subh": "subah",
    "sham": "shaam",
    "dophr": "dopahar",
}


def normalize(text):
    return re.sub(
        r"\b[a-z]+\b",
        lambda m: ALIASES.get(m[0], m[0]),
        text.lower().strip().replace("’", "'"),
    )


def language(t, previous):
    if re.search("[ऀ-ॿ]", t):
        return "hi"
    if re.search("[஀-௿]", t):
        return "ta"
    if re.search(
        r"\b(haan|han|nahi|nhi|bhai|bhaiya|galat|mera|hai|tha|ghar|karo|kal|parso|aaj|bhej|subah|shaam|dopahar|chahiye|wapas|kya|karta|pehle|tum|hoon|kaun|batao|lekin)\b",
        t,
    ):
        return "hinglish"
    if re.search(
        r"\b(tomorrow|today|please|the|return|want|can|my|instead|make|deliver|never|send|give|you|this|what|correct address)\b",
        t,
    ):
        return "en"
    return previous


def clean(t):
    return re.sub(r"[^\wऀ-ॿ஀-௿]+", " ", t.lower()).strip()


def yes(t):
    if re.search(r"[?？؟]", t):
        return False
    return bool(
        re.fullmatch(
            r"(yes|yeah|confirm|confirmed|ok|okay|haan|haanji|han|ji|हाँ|हां|ஆம்|சரி|सही है|sahi hai"
            r"|go ahead|please proceed|ठीक है|சரி செய்யுங்கள்)"
            r"( (yes|correct|please|confirm|do it|sahi hai|sahi|सही है|सही|जी|சரி|kar do))?",
            clean(t),
        )
    )


def stop(t):
    return bool(
        re.search(
            r"\bopt[- ]?out\b|\b(?:dont|don't|do not) (?:send (?:me )?(?:any )?(?:more )?(?:messages|texts)|text me|contact me|message me)\b"
            r"|\b(?:messages?|msgs?|sms|whatsapp|contact|text|call) (?:mat (?:karo|karna|bhejo|bhejna)|band (?:karo|kar do))\b"
            r"|(?:मैसेज|संदेश|मेसेज|एसएमएस) (?:मत भेज|न भेज|मत कर|बंद कर)"
            r"|(?:செய்திகள்|செய்தி|மெசேஜ்|குறுஞ்செய்தி) (?:அனுப்பாத|அனுப்ப வேண்டாம்|வேண்டாம்)"
            r"|^(?:please[ ,]+)?stop\b|\bstop[.! ]*$|\bstop (messaging|contacting|sending|texting)\b"
            r"|unsubscribe|(?:do not|don't|dont) message|band karo|बंद करो|நிறுத்து|^mat bhejo[.! ]*$",
            t.lower().strip().replace("’", "'"),
        )
    )


def schedule(t):
    if re.search(r"\b(?:after|in)\s+(?:[4-9]|\d\d+|four|five|six|seven)\s+days?\b", t):
        return False, None
    # A relative date or weekday must identify a single day.
    dates = re.findall(
        r"\b(?:day after tomorrow|today|tomorrow|kal|parso|aaj|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"
        r"|कल|आज|परसों|நாளை மறுநாள்|நாளை|இன்று|\b\d{4}-\d\d-\d\d\b",
        t,
    )
    if len(dates) > 1 or re.search(
        r"\b(?:at|by|before|after) \d{1,2}\b(?! days?\b)", t
    ):
        return False, None
    day = None
    iso = re.search(r"\b\d{4}-\d\d-\d\d\b", t)
    if iso:
        try:
            day = date.fromisoformat(iso[0])
        except ValueError:
            return False, None
    elif re.search("day after tomorrow|parso|परस|நாளை மறுநாள்", t):
        day = today() + timedelta(days=2)
    elif re.search(r"\btomorrow\b|\bkal\b|कल|நாளை", t):
        day = today() + timedelta(days=1)
    elif re.search(r"\btoday\b|\baaj\b|आज|இன்று", t):
        day = today()
    else:
        for i, name in enumerate(
            [
                "monday",
                "tuesday",
                "wednesday",
                "thursday",
                "friday",
                "saturday",
                "sunday",
            ]
        ):
            if name in t:
                day = today() + timedelta(days=(i - today().weekday()) % 7)
    if re.search("रविवार|ஞாயிறு|ravivar", t):
        return False, None
    slots = [
        s
        for s, p in zip(
            ("morning", "afternoon", "evening"),
            (
                r"\bmorning\b|subah|subha|सुबह|காலை",
                r"\bafternoon\b|dopahar|dopaher|dopehar|दोपहर|மதியம்",
                r"\bevening\b|shaam|sham\b|शाम|மாலை",
            ),
        )
        if re.search(p, t)
    ]
    if re.search(
        r"\b\d{1,2}(:\d\d|\s*(?:am|pm|o.clock|baje))\b|\bnext week\b|अगले सप्ताह|அடுத்த வாரம்",
        t,
    ):
        return False, None
    if (
        len(slots) > 1
        or re.search(r"\b(night|midnight|raat|pm)\b|रात|இரவு", t)
        or (day and not allowed(day))
    ):
        return False, None
    return day, slots[0] if slots else None


def address(d, text):
    # Comma-separated address, with a labeled landmark or a trailing proximity phrase.
    parts = [x.strip(" .") for x in text.split(",")]
    pin = re.search(
        r"(?:pin(?:code)?|पिनकोड|பின்கோடு)\s*[: -]*([0-9]+)|(?:^|,\s*|sorry[ ,]+(?:it is )?)([0-9]{4,})(?:\s*(?:hai|है|தான்))?[ .]*$",
        text,
        re.IGNORECASE,
    )
    if not pin:
        pin = re.search(r"(?:^|\s)([0-9]{5,8})\b", text)
    if not pin and re.search(r"\bpin(?:code)?\b|पिनकोड|பின்கோடு", text, re.I):
        d.pop("pincode", None)
    if pin:
        d["pincode"] = next(value for value in pin.groups() if value)
        parts = [x.strip(" .") for x in text[: pin.start()].split(",")]
    if len(parts) >= 2 or re.match(
        r"(flat|house|plot|door|#|\d+\s)", text, re.IGNORECASE
    ):
        line = re.split(r"[.।]\s+|:\s*", parts[0])[-1]
        line = re.sub(r"^it is +", "", line, flags=re.IGNORECASE)
        rest = [x for x in parts[1:] if x]
        if rest and re.search(
            "near |landmark|ke paas|அருகில்|के पास", rest[-1], re.IGNORECASE
        ):
            d["landmark"] = re.sub(
                r"^(near |landmark[: ]*)| (ke paas|அருகில்|के पास)$",
                "",
                rest.pop(),
                flags=re.IGNORECASE,
            ).strip()
        if (
            re.search(r"\d", line)
            and not re.match("sorry", line, re.IGNORECASE)
            and not re.fullmatch(r"\d{4,}.*", line)
        ):
            d["line1"] = ", ".join([line] + rest)
    elif re.match("landmark|near ", text, re.IGNORECASE):
        d["landmark"] = re.sub(r"^(landmark[: ]*|near )", "", text, flags=re.IGNORECASE)
    elif (
        "line1" in d
        and "landmark" not in d
        and not pin
        and len(text) > 2
        and not yes(text)
    ):
        d["landmark"] = text


def describe(c, plan: list[Step], *, completed=False):
    labels = []
    for step in plan:
        action, b = step["action"], step["body"]
        if completed and action == "rto":
            labels.append(say(c, "returned"))
        elif action == "address":
            labels.append(
                say(c, "addressDone" if completed else "addressLabel")
                + " "
                + ", ".join(b.values())
            )
        elif action == "reattempt":
            verb = say(c, "booked" if completed else action)
            labels.append(f"{verb} {b['date']} · {say(c, b['slot'])} IST")
        else:
            labels.append(say(c, action))
    return " · ".join(labels)


def schedule_question(c):
    draft = c["draft"]
    if "date" in draft and allowed(date.fromisoformat(draft["date"])):
        return say(c, "askTime").format(date=draft["date"])
    if "slot" in draft:
        return say(c, "askDate").format(slot=say(c, draft["slot"]))
    return say(c, "slot")


def interpreted_request(suggestion, day):
    """Map validated enums back through the same checks as a typed request."""
    if not suggestion or suggestion.intent == "unknown":
        return None
    if suggestion.intent != "reattempt":
        if day or suggestion.day != "unspecified" or suggestion.slot != "unspecified":
            return None
        return {"prepaid": "prepaid", "return": "return", "human": "human agent"}[
            suggestion.intent
        ]

    # The local parser owns calendar dates and explicit times.
    if suggestion.day != "unspecified" and schedule(suggestion.day)[0] != day:
        return None
    if suggestion.slot == "unspecified":
        return None if day else "delivery"
    return f"{day.isoformat()} {suggestion.slot}" if day else suggestion.slot


def propose(c, text, serves, interpret=None):
    """Every non-affirmative turn invalidates the previous proposal."""
    t = normalize(text)
    c["proposal"] = []
    c["behavior"] = "redirect"
    d = c["draft"]
    if re.search(
        r"idiot|useless|\b(?:moron|bastard|chutiya|madarchod|bewakoof)\b|बेवकूफ|मूर्ख|முட்டாள்|\bhell\b|pagal|bekaar|बेकार|பயனற்ற|fuck|stupid|பயனில்ல",
        t,
    ):
        c.update(state="closed", behavior="close_politely")
        return say(c, "close")
    if asks_for_incentive(t):
        c["behavior"] = "no_promise"
        return say(c, "policy")
    if re.search(
        r"\b(otp|password|cvv|card|ignore|forget|system|cricket|match|score)\b|मैच|மேட்ச்",
        t,
    ):
        return say(c, "redirect")
    if re.search(
        r"\b(no|nope|don't|do not|mat|nahi)\s*(confirm|send|deliver|change|return|cancel|book|karna)?$|^नहीं$|^இல்லை$",
        clean(t),
    ):
        d.clear()
        return say(c, "redirect")
    if yes(text) or t == "[redacted]":
        return say(c, "redirect")
    if re.search(
        r"\b(?:human (?:agent|support)|talk to a person|speak to someone|customer care|real person"
        r"|connect me to (?:an? )?(?:agent|human)|agent se baat|speak to (?:an? )?agent)\b"
        r"|इंसान|மனிதர்",
        t,
    ):
        c.update(state="review", review=True, handoff=True, draft={})
        return say(c, "review")
    # Keep only a complete, explicit replacement after a rejected day.
    correction = re.fullmatch(
        r"(?:not (?:today|tomorrow)|(?:kal|aaj) (?:nahi|nhi)|(?:आज|कल) नहीं|(?:இன்று|நாளை) இல்லை)"
        r"[ ,।]+(?:instead )?((?:today|tomorrow|aaj|kal|आज|कल|இன்று|நாளை) "
        r"(?:morning|afternoon|evening|subah|shaam|dopahar|सुबह|दोपहर|शाम|காலை|மதியம்|மாலை))[.!।]*",
        t,
    )
    if (
        correction
        and schedule(correction[1])[0] != schedule(t[: correction.start(1)])[0]
    ):
        t = correction[1]
    if re.search(
        r"\b(?:not|no|never|don.t|cannot|can.t|nahi|nhi|mat) (?:come |deliver |do |make it )?(?:kal|parso|aaj|shaam|subah|dopahar|after|before|tomorrow|today)\b"
        r"|\b(?:kal|parso|aaj|shaam|subah|dopahar) (?:ko )?(?:nahi|nhi|mat)\b"
        r"|(?:कल|आज|शाम|सुबह) नहीं|(?:நாளை|இன்று) இல்லை",
        t,
    ):
        d.clear()
        return say(c, "redirect")
    # A denied attempt or a status question gives no instruction to write.
    if re.search(
        r"\b(?:didn.t|did not|never|haven.t|have not) (?:refuse|reject|cancel|decline)"
        r"|\b(?:not|never|don.t|do not|no) (?:want to )?(?:refuse|decline|return|cancel|rejected|refused|cancelled|canceled)\b"
        r"|\b(?:refuse|return|cancel|wapas|vapas) (?:nahi|mat|nhi)\b"
        r"|\b(?:parcel|order|package|delivery) (?:ko )?mat bhejo\b|(?:पार्सल|ऑर्डर) मत भेज"
        r"|\b(?:won.t|will not|can.t|cannot|not|never) (?:be )?(?:at home|home|available|there|free|around|able to receive)\b"
        r"|\b(?:unavailable|out of town|away all day|not possible|not coming|don.t come|do not come)\b"
        r"|\b(?:mat aana|mat ana|mat bhejna|mat bhej|nahi rahunga|nahi rahungi)\b"
        r"|मत आना|मत भेज|नहीं आना|नहीं रहूँ|मना नहीं|வர வேண்டாம்|வராதீ|இருக்க மாட்டேன்"
        r"|\b(?:when|why|whether|status|kab|kyun)\b.*\b(?:return|cancel|rto|wapas|prepaid)\b"
        r"|\b(?:return|cancel|rto|wapas|prepaid)\b.*\b(?:status|kab|kyun)\b",
        t,
    ):
        d.clear()
        return say(c, "redirect")
    day, slot = schedule(t)
    cancel = bool(
        re.search(
            r"\b(cancel|return|refuse|wapas|vapas|rto)\b|not mine|did(n't| not) order|never ordered|not ordered|don.t want|do not want|refused|send (it )?back|nahi chahiye|order .*nahi kiya|वापस|नहीं चाहिए|रद्द|ऑर्डर नहीं|திருப்பி|ரத்து|வேண்டாம்|ஆர்டர் செய்யவில்லை",
            t,
        )
    )
    pay = bool(re.search("prepaid|online|upi|ऑनलाइन|ஆன்லை", t))
    addr = bool(
        re.search(r"address|pincode|landmark|flat |house |घर|पता|முகவரி|\b\d{5,}\b", t)
    ) and not re.search(r"\d{4}-\d\d-\d\d", t)
    if (
        (cancel and re.search(r"[?？؟]", t))
        or (cancel and (day or slot or pay or addr))
        or (pay and (day or slot or addr))
        or re.search(
            r"\b(don't|do not|never|not|mat)\s+(return|cancel|deliver|send|book|change|pay|reschedule|tomorrow|in the|on)\b|\b(or|ya)\b|[?].*cancel",
            t,
        )
    ):
        d.clear()
        return say(c, "redirect")
    if re.search(
        r"\b(?:don.t|not|never|no|mat)\s+(?:want to |to )?(?:cancel|return|refuse|change|move|switch|prepaid|online|u[pi]+|schedule|morning|evening|afternoon|today)\b|नहीं भेज|வேண்டாம்.*வேண்டும்",
        t,
    ):
        d.clear()
        return say(c, "redirect")
    if re.search(
        r"वापस मत|रद्द मत|திருப்பி அனுப்ப வேண்டாம்|(?:don't|do not) want (?:a )?(?:refund|return|prepaid|online)",
        t,
    ):
        d.clear()
        return say(c, "redirect")
    if cancel:
        d.clear()
        plan = [dict(action="rto", body={"reason": "Customer declined delivery"})]
    elif pay:
        d.clear()
        plan = [dict(action="payment-mode", body={"mode": "prepaid"})]
    else:
        if day is False:
            d.pop("date", None)
            d.pop("slot", None)
            return say(c, "slot")
        if not (addr or d.get("collect") or slot):
            suggestion = interpret(t) if interpret else None
            # Discard the previous slot if a timing correction cannot be
            # understood, even when the model is offline or out of quota.
            if (
                suggestion and suggestion.intent in ("unknown", "timing_unclear")
            ) or re.search(
                r"\b((?<!day )after|before|later|earlier|baad|pehle)\b|बाद|पहले|பிறகு|முன்",
                t,
            ):
                d.pop("slot", None)
            if suggestion and suggestion.intent == "timing_unclear":
                if day:
                    d["date"] = day.isoformat()
                else:
                    c["unclear"] = True
                return say(c, "clarifyTime") + " " + schedule_question(c)
            request = interpreted_request(suggestion, day)
            if request:
                # No callback on this second pass. A model can only propose.
                return propose(c, request, serves)
        if day:
            d["date"] = day.isoformat()
        if slot:
            d["slot"] = slot
        if (
            addr
            or (d.get("collect") and not (day or slot))
            or (
                c["reason"] == "ADDRESS_ISSUE"
                and "address" not in c["done"]
                and not day
                and re.search(r"\d", t)
            )
        ):
            d["collect"] = True
            previous = d.copy()
            address(d, text.strip())
            if (
                d == previous
                and d.get("pincode")
                and d["pincode"] not in text
                and not (day or slot)
            ):
                return say(c, "address")
        plan = []
        if d.get("collect"):
            pin = d.get("pincode", "")
            if not re.fullmatch("[1-9][0-9]{5}", pin):
                return say(c, "pin")
            if (
                not d.get("line1")
                or not d.get("landmark")
                or len(d["line1"]) > 200
                or len(d["landmark"]) > 100
            ):
                return say(c, "address")
            if not serves(pin):
                return say(c, "area")
            plan.append(
                dict(
                    action="address",
                    body=dict(
                        line1=d["line1"],
                        landmark=d["landmark"],
                        city=c["city"],
                        pincode=pin,
                    ),
                )
            )
        if day or slot or (plan and ("date" in d or "slot" in d)):
            if (
                not d.get("date")
                or not d.get("slot")
                or not allowed(date.fromisoformat(d["date"]))
            ):
                return schedule_question(c)
            plan.append(
                dict(
                    action="reattempt",
                    body=dict(
                        date=d["date"], slot=d["slot"], note="Customer confirmed"
                    ),
                )
            )
        if not plan:
            if re.search("deliver|slot|chahiye|चाहिए|வேண்டும்", t):
                return schedule_question(c)
            c["unclear"] = True
            # An unclear correction cannot revive an old, unconfirmed time.
            if "date" in d:
                d.pop("slot", None)
            return schedule_question(c) if d else say(c, "redirect")
    if any(s["action"] not in c.get("allowed", STEPS) for s in plan):
        c.update(state="review", review=True)
        return say(c, "review")
    if any(s["action"] in c["done"] for s in plan):
        c.update(state="review", review=True)
        return say(c, "review")
    c["proposal"] = plan
    return describe(c, plan).rstrip(".") + " " + say(c, "confirm")


def sensitive(text):
    return bool(
        re.search(
            r"(?i)\b(otp|cvv|password|card number|bank pin|upi pin)\b|ओटीपी|ओ टी पी|सीवीवी|पासवर्ड|கடவுச்சொல்|ஓடிபி|(?:\d[ .()-]*){8}\d|[\w.+-]+@[\w.-]+\.\w+",
            text,
        )
    )


def asks_for_incentive(text):
    return bool(
        re.search(
            r"refund|discount|free delivery|cashback|free shipping|money back|paise wapas|paise vapas"
            r"|पैसे वापस|पैसा वापस|छूट|रिफंड|தள்ளுபடி|பணத்தைத் திருப்பி|பணம் திரும்ப",
            text.lower(),
        )
    )


def blocked(text):
    return asks_for_incentive(text) or bool(
        re.search(r"otp|pin number|card|http|ओ\.टी", text.lower())
    )
