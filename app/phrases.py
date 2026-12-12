"""Fixed sentences GharKidhar says around the customer's saved directions.

Directions themselves always come from the customer's confirmed route. These
templates only ask questions, acknowledge, or hand off — so they are written by
hand in each language instead of being generated.

Each entry: lang -> (spoken text, on-screen text). Hindi is spoken in Devanagari
(BUG-003: the voice engine reads Devanagari best) and shown in Roman Hinglish.
"""

LANGS = ("hi", "mr", "en")

P = {
    "ask_start": {
        "hi": ("आपको अभी क्या दिख रहा है?", "Aapko abhi kya dikh raha hai?"),
        "mr": ("तुम्हाला आत्ता काय दिसत आहे?", "तुम्हाला आत्ता काय दिसत आहे?"),
        "en": ("What can you see right now?", "What can you see right now?"),
    },
    "report_next": {
        "hi": ("{to} पहुँचकर बताइए।", "{to} pahunch kar batana."),
        "mr": ("{to} ला पोहोचल्यावर सांगा.", "{to} ला पोहोचल्यावर सांगा."),
        "en": ("Tell me when you reach {to}.", "Tell me when you reach {to}."),
    },
    "which_of": {
        "hi": ("आपको {opts} दिख रहा है?", "Aapko {opts} dikh raha hai?"),
        "mr": ("तुम्हाला {opts} दिसत आहे?", "तुम्हाला {opts} दिसत आहे?"),
        "en": ("Can you see {opts}?", "Can you see {opts}?"),
    },
    "vague": {
        "hi": ("कौन सा बोर्ड या दुकान दिख रही है — {opts}?", "Kaunsa board ya dukaan dikh rahi hai — {opts}?"),
        "mr": ("कोणता बोर्ड किंवा दुकान दिसत आहे — {opts}?", "कोणता बोर्ड किंवा दुकान दिसत आहे — {opts}?"),
        "en": ("Which sign or shop can you see — {opts}?", "Which sign or shop can you see — {opts}?"),
    },
    "fragment": {
        "hi": ("सिर्फ़ \"{frag}\" सुनाई दिया। कौन सा — {opts}?", "Sirf \"{frag}\" sunai diya. Kaunsa — {opts}?"),
        "mr": ("फक्त \"{frag}\" ऐकू आलं. कोणतं — {opts}?", "फक्त \"{frag}\" ऐकू आलं. कोणतं — {opts}?"),
        "en": ("I only caught \"{frag}\". Which one — {opts}?", "I only caught \"{frag}\". Which one — {opts}?"),
    },
    "which_dup": {
        "hi": ("यहाँ दो {name} हैं। आपके सामने कौन सा है — {opts}?", "Yahan do {name} hain. Aapke saamne kaunsa hai — {opts}?"),
        "mr": ("इथे दोन {name} आहेत. तुमच्या समोर कोणते आहे — {opts}?", "इथे दोन {name} आहेत. तुमच्या समोर कोणते आहे — {opts}?"),
        "en": ("There are two {name}s. Which one is in front of you — {opts}?", "There are two {name}s. Which one is in front of you — {opts}?"),
    },
    "dup_no_feature": {
        "hi": ("यहाँ दो {name} हैं और ग्राहक ने फ़र्क नहीं बताया। ग्राहक से बात करें?", "Yahan do {name} hain aur customer ne farak nahi bataya. Customer se baat karein?"),
        "mr": ("इथे दोन {name} आहेत आणि ग्राहकाने फरक सांगितलेला नाही. ग्राहकाशी बोलायचं?", "इथे दोन {name} आहेत आणि ग्राहकाने फरक सांगितलेला नाही. ग्राहकाशी बोलायचं?"),
        "en": ("There are two {name}s and the customer didn't say how to tell them apart. Contact the customer?", "There are two {name}s and the customer didn't say how to tell them apart. Contact the customer?"),
    },
    "destination": {
        "hi": ("ठीक है, आपको {to} जाना है। अभी आपको क्या दिख रहा है?", "Theek hai, aapko {to} jaana hai. Abhi aapko kya dikh raha hai?"),
        "mr": ("ठीक आहे, तुम्हाला {to} ला जायचं आहे. आत्ता तुम्हाला काय दिसत आहे?", "ठीक आहे, तुम्हाला {to} ला जायचं आहे. आत्ता तुम्हाला काय दिसत आहे?"),
        "en": ("Okay, you want to get to {to}. What can you see right now?", "Okay, you want to get to {to}. What can you see right now?"),
    },
    "not_seen": {
        "hi": ("कोई बात नहीं। अभी आपको क्या दिख रहा है — {opts}?", "Koi baat nahi. Abhi aapko kya dikh raha hai — {opts}?"),
        "mr": ("हरकत नाही. आत्ता तुम्हाला काय दिसत आहे — {opts}?", "हरकत नाही. आत्ता तुम्हाला काय दिसत आहे — {opts}?"),
        "en": ("No problem. What can you see now — {opts}?", "No problem. What can you see now — {opts}?"),
    },
    "unknown_place": {
        "hi": ("{place} ग्राहक के बताए रास्ते में नहीं है। क्या आपको {opts} दिख रहा है?", "{place} customer ke bataye raaste mein nahi hai. Kya aapko {opts} dikh raha hai?"),
        "mr": ("{place} ग्राहकाने सांगितलेल्या रस्त्यात नाही. तुम्हाला {opts} दिसत आहे का?", "{place} ग्राहकाने सांगितलेल्या रस्त्यात नाही. तुम्हाला {opts} दिसत आहे का?"),
        "en": ("{place} isn't on the customer's saved route. Can you see {opts}?", "{place} isn't on the customer's saved route. Can you see {opts}?"),
    },
    "gap_before": {
        "hi": ("मेरे पास सिर्फ़ {from_} से घर तक का रास्ता है। क्या आपको {from_} दिख रहा है?", "Mere paas sirf {from_} se ghar tak ka raasta hai. Kya aapko {from_} dikh raha hai?"),
        "mr": ("माझ्याकडे फक्त {from_} पासून घरापर्यंतचा रस्ता आहे. तुम्हाला {from_} दिसत आहे का?", "माझ्याकडे फक्त {from_} पासून घरापर्यंतचा रस्ता आहे. तुम्हाला {from_} दिसत आहे का?"),
        "en": ("I only have directions from {from_} to the house. Can you see {from_}?", "I only have directions from {from_} to the house. Can you see {from_}?"),
    },
    "gap_after": {
        "hi": ("ग्राहक ने {from_} से आगे का रास्ता नहीं बताया है। ग्राहक से बात करें?", "Customer ne {from_} se aage ka raasta nahi bataya hai. Customer se baat karein?"),
        "mr": ("ग्राहकाने {from_} पासून पुढचा रस्ता सांगितलेला नाही. ग्राहकाशी बोलायचं?", "ग्राहकाने {from_} पासून पुढचा रस्ता सांगितलेला नाही. ग्राहकाशी बोलायचं?"),
        "en": ("The customer hasn't saved directions beyond {from_}. Contact the customer?", "The customer hasn't saved directions beyond {from_}. Contact the customer?"),
    },
    "unclear": {
        "hi": ("समझ नहीं आया। कौन सा बोर्ड या दुकान दिख रही है?", "Samajh nahi aaya. Kaunsa board ya dukaan dikh rahi hai?"),
        "mr": ("समजलं नाही. कोणता बोर्ड किंवा दुकान दिसत आहे?", "समजलं नाही. कोणता बोर्ड किंवा दुकान दिसत आहे?"),
        "en": ("I didn't catch that. Which sign or shop can you see?", "I didn't catch that. Which sign or shop can you see?"),
    },
    "offer_choices": {
        "hi": ("अभी भी पक्का नहीं हुआ। नीचे से जगह चुनिए, टाइप कीजिए, या ग्राहक से बात कीजिए।", "Abhi bhi pakka nahi hua. Neeche se jagah chuniye, type kijiye, ya customer se baat kijiye."),
        "mr": ("अजूनही नक्की झालं नाही. खालून जागा निवडा, टाइप करा, किंवा ग्राहकाशी बोला.", "अजूनही नक्की झालं नाही. खालून जागा निवडा, टाइप करा, किंवा ग्राहकाशी बोला."),
        "en": ("Still not sure where you are. Pick a place below, type it, or contact the customer.", "Still not sure where you are. Pick a place below, type it, or contact the customer."),
    },
    "ack": {
        "hi": ("ठीक है।", "Theek hai."),
        "mr": ("ठीक आहे.", "ठीक आहे."),
        "en": ("Okay.", "Okay."),
    },
    "arrived": {
        "hi": ("बढ़िया, आप पहुँच गए। रास्ता बताना बंद। ऑर्डर अपनी डिलीवरी ऐप में पूरा कीजिए।", "Badhiya, aap pahunch gaye. Raasta batana band. Order apni delivery app mein poora kijiye."),
        "mr": ("छान, तुम्ही पोहोचलात. मार्गदर्शन बंद. ऑर्डर तुमच्या डिलिव्हरी ॲपमध्ये पूर्ण करा.", "छान, तुम्ही पोहोचलात. मार्गदर्शन बंद. ऑर्डर तुमच्या डिलिव्हरी ॲपमध्ये पूर्ण करा."),
        "en": ("Great, you've arrived. Directions have ended. Complete the order in your delivery app.", "Great, you've arrived. Directions have ended. Complete the order in your delivery app."),
    },
    "blocked_alt": {
        "hi": ("ठीक है, {via} बंद है। ग्राहक का दूसरा रास्ता:", "Theek hai, {via} band hai. Customer ka doosra raasta:"),
        "mr": ("ठीक आहे, {via} बंद आहे. ग्राहकाने सांगितलेला दुसरा रस्ता:", "ठीक आहे, {via} बंद आहे. ग्राहकाने सांगितलेला दुसरा रस्ता:"),
        "en": ("Okay, {via} is closed. The customer's other way:", "Okay, {via} is closed. The customer's other way:"),
    },
    "blocked_none": {
        "hi": ("{via} बंद है और ग्राहक ने दूसरा रास्ता नहीं बताया है। ग्राहक से बात करें?", "{via} band hai aur customer ne doosra raasta nahi bataya hai. Customer se baat karein?"),
        "mr": ("{via} बंद आहे आणि ग्राहकाने दुसरा रस्ता सांगितलेला नाही. ग्राहकाशी बोलायचं?", "{via} बंद आहे आणि ग्राहकाने दुसरा रस्ता सांगितलेला नाही. ग्राहकाशी बोलायचं?"),
        "en": ("{via} is closed and the customer hasn't saved another way. Contact the customer?", "{via} is closed and the customer hasn't saved another way. Contact the customer?"),
    },
    "conflict": {
        "hi": ("पक्का कर लूँ — आप अभी कहाँ हैं: {opts}?", "Pakka kar loon — aap abhi kahan hain: {opts}?"),
        "mr": ("खात्री करतो — तुम्ही आत्ता कुठे आहात: {opts}?", "खात्री करतो — तुम्ही आत्ता कुठे आहात: {opts}?"),
        "en": ("Let me check — where are you right now: {opts}?", "Let me check — where are you right now: {opts}?"),
    },
    "rev_changed": {
        "hi": ("ग्राहक ने रास्ता अपडेट किया है। अभी आपको क्या दिख रहा है?", "Customer ne raasta update kiya hai. Abhi aapko kya dikh raha hai?"),
        "mr": ("ग्राहकाने रस्ता अपडेट केला आहे. आत्ता तुम्हाला काय दिसत आहे?", "ग्राहकाने रस्ता अपडेट केला आहे. आत्ता तुम्हाला काय दिसत आहे?"),
        "en": ("The customer updated the directions. What can you see right now?", "The customer updated the directions. What can you see right now?"),
    },
    "no_route": {
        "hi": ("ग्राहक ने अभी रास्ता सेव नहीं किया है। ग्राहक से बात करें?", "Customer ne abhi raasta save nahi kiya hai. Customer se baat karein?"),
        "mr": ("ग्राहकाने अजून रस्ता सेव्ह केलेला नाही. ग्राहकाशी बोलायचं?", "ग्राहकाने अजून रस्ता सेव्ह केलेला नाही. ग्राहकाशी बोलायचं?"),
        "en": ("The customer hasn't saved directions yet. Contact the customer?", "The customer hasn't saved directions yet. Contact the customer?"),
    },
    "ended": {
        "hi": ("रास्ता बताना बंद कर दिया।", "Raasta batana band kar diya."),
        "mr": ("मार्गदर्शन थांबवलं.", "मार्गदर्शन थांबवलं."),
        "en": ("Directions stopped.", "Directions stopped."),
    },
    "reconnect": {
        "hi": ("नेटवर्क वापस आ गया। अभी आपको क्या दिख रहा है?", "Network wapas aa gaya. Abhi aapko kya dikh raha hai?"),
        "mr": ("नेटवर्क परत आलं. आत्ता तुम्हाला काय दिसत आहे?", "नेटवर्क परत आलं. आत्ता तुम्हाला काय दिसत आहे?"),
        "en": ("You're back online. What can you see right now?", "You're back online. What can you see right now?"),
    },
    # B4: a step the customer marked as closed at certain hours (times pre-formatted per language;
    # Hindi speech uses {from_d}/{to_d} in Devanagari).
    "closed_now_alt": {
        "hi": ("इस समय {via} वाला रास्ता बंद रहता है ({from_d} से {to_d} तक)। ग्राहक का दूसरा रास्ता:", "Is samay {via} wala raasta band rehta hai ({from_} se {to} tak). Customer ka doosra raasta:"),
        "mr": ("{via} चा रस्ता या वेळी बंद असतो ({from_} ते {to}). ग्राहकाने सांगितलेला दुसरा रस्ता:", "{via} चा रस्ता या वेळी बंद असतो ({from_} ते {to}). ग्राहकाने सांगितलेला दुसरा रस्ता:"),
        "en": ("The {via} way is closed at this hour ({from_} to {to}). The customer's other way:", "The {via} way is closed at this hour ({from_} to {to}). The customer's other way:"),
    },
    "closed_now_none": {
        "hi": ("इस समय {via} वाला रास्ता बंद रहता है ({from_d} से {to_d} तक) और ग्राहक ने दूसरा रास्ता नहीं बताया है। ग्राहक से बात करें?", "Is samay {via} wala raasta band rehta hai ({from_} se {to} tak) aur customer ne doosra raasta nahi bataya hai. Customer se baat karein?"),
        "mr": ("{via} चा रस्ता या वेळी बंद असतो ({from_} ते {to}) आणि ग्राहकाने दुसरा रस्ता सांगितलेला नाही. ग्राहकाशी बोलायचं?", "{via} चा रस्ता या वेळी बंद असतो ({from_} ते {to}) आणि ग्राहकाने दुसरा रस्ता सांगितलेला नाही. ग्राहकाशी बोलायचं?"),
        "en": ("The {via} way is closed at this hour ({from_} to {to}) and the customer hasn't saved another way. Contact the customer?", "The {via} way is closed at this hour ({from_} to {to}) and the customer hasn't saved another way. Contact the customer?"),
    },
    # B3: the rider says a landmark has closed / is gone. The customer is asked; the route doesn't change.
    "gone_noted": {
        "hi": ("ठीक है, {name} के बारे में ग्राहक को बता दिया। अभी आपको क्या दिख रहा है — {opts}?", "Theek hai, {name} ke baare mein customer ko bata diya. Abhi aapko kya dikh raha hai — {opts}?"),
        "mr": ("ठीक आहे, {name} बद्दल ग्राहकाला सांगितलं. आत्ता तुम्हाला काय दिसत आहे — {opts}?", "ठीक आहे, {name} बद्दल ग्राहकाला सांगितलं. आत्ता तुम्हाला काय दिसत आहे — {opts}?"),
        "en": ("Okay, I've told the customer about {name}. What can you see now — {opts}?", "Okay, I've told the customer about {name}. What can you see now — {opts}?"),
    },
    "gone_noted_none": {
        "hi": ("ठीक है, {name} के बारे में ग्राहक को बता दिया। अभी आपको क्या दिख रहा है?", "Theek hai, {name} ke baare mein customer ko bata diya. Abhi aapko kya dikh raha hai?"),
        "mr": ("ठीक आहे, {name} बद्दल ग्राहकाला सांगितलं. आत्ता तुम्हाला काय दिसत आहे?", "ठीक आहे, {name} बद्दल ग्राहकाला सांगितलं. आत्ता तुम्हाला काय दिसत आहे?"),
        "en": ("Okay, I've told the customer about {name}. What can you see now?", "Okay, I've told the customer about {name}. What can you see now?"),
    },
    # The CUSTOMER confirmed the landmark is gone: riders are never sent from or to it.
    "lm_gone": {
        "hi": ("ग्राहक ने बताया है कि {name} अब बंद हो गया है। अभी आपको क्या दिख रहा है — {opts}?", "Customer ne bataya hai ki {name} ab band ho gaya hai. Abhi aapko kya dikh raha hai — {opts}?"),
        "mr": ("ग्राहकाने सांगितलं आहे की {name} आता बंद झालं आहे. आत्ता तुम्हाला काय दिसत आहे — {opts}?", "ग्राहकाने सांगितलं आहे की {name} आता बंद झालं आहे. आत्ता तुम्हाला काय दिसत आहे — {opts}?"),
        "en": ("The customer says {name} has closed. What can you see now — {opts}?", "The customer says {name} has closed. What can you see now — {opts}?"),
    },
    "lm_gone_none": {
        "hi": ("ग्राहक ने बताया है कि {name} अब बंद हो गया है, और उसके बिना का रास्ता अभी नहीं बताया है। ग्राहक से बात करें?", "Customer ne bataya hai ki {name} ab band ho gaya hai, aur uske bina ka raasta abhi nahi bataya hai. Customer se baat karein?"),
        "mr": ("ग्राहकाने सांगितलं आहे की {name} आता बंद झालं आहे, आणि त्याशिवायचा रस्ता अजून सांगितलेला नाही. ग्राहकाशी बोलायचं?", "ग्राहकाने सांगितलं आहे की {name} आता बंद झालं आहे, आणि त्याशिवायचा रस्ता अजून सांगितलेला नाही. ग्राहकाशी बोलायचं?"),
        "en": ("The customer says {name} has closed and hasn't saved a way around it yet. Contact the customer?", "The customer says {name} has closed and hasn't saved a way around it yet. Contact the customer?"),
    },
    "or": {"hi": (" या ", " ya "), "mr": (" की ", " की "), "en": (" or ", " or ")},
}


def say(key: str, lang: str, **kw) -> tuple[str, str]:
    lang = lang if lang in LANGS else "hi"
    sp, disp = P[key][lang]
    if "opts" in kw and isinstance(kw["opts"], (list, tuple)):
        o_sp, o_disp = P["or"][lang]
        names = list(kw["opts"])
        kw_sp = dict(kw, opts=(", ".join(names[:-1]) + o_sp + names[-1]) if len(names) > 1 else (names[0] if names else ""))
        kw_disp = dict(kw, opts=(", ".join(names[:-1]) + o_disp + names[-1]) if len(names) > 1 else (names[0] if names else ""))
        return sp.format(**kw_sp), disp.format(**kw_disp)
    return sp.format(**kw), disp.format(**kw)


def client_strings() -> dict:
    """Static sentences the browser needs without a server round trip."""
    return {k: {lang: P[k][lang] for lang in LANGS} for k in ("ask_start", "reconnect", "ended", "no_route")}
