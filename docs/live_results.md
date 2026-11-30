# Live provider check

Run: 2026-11-30 22:08. Rider audio is **ElevenLabs-synthesised speech** (not a human voice); noise is synthetic broadband + 70 Hz rumble.

**19/19 turns matched the expected decision.** Server time per voice turn (STT + decide + TTS + save): median 1696 ms, max 3000 ms (add network + playback start on the phone).

Providers: customer STT `elevenlabs:scribe_v1`, rider STT `groq:whisper-large-v3`, language model `openai/gpt-oss-120b`, TTS `eleven_flash_v2_5`, storage `supabase`.

**Customer recording → Scribe** (1849 ms): Station के East Gate पे हो तो Station Road Flyover से West Side आओ। West Gate के बाहर Amul है। Amul की तरफ मुंह करके खड़े हो तो left वाली गली में तीसरा घर मेरा है।
**Groq draft** (3754 ms): s1 l1→l2:  Station ke East Gate pe ho to Station Road Flyover se West Side aao. | s2 l2→l3:  West Gate ke bahar Amul hai. | s3 l3→home: Amul ki taraf muh karke khade ho left wali gali mein teesra ghar mera hai.
**Spoken correction** heard as “तीसरा नहीं, चौथा घर।” → pending on s3: left wali gali mein chautha ghar mera hai.
**Published** rev 1

### Order GK-1042 (railway route, recorded + corrected above)

| case | lang | heard (STT) | engine | action | step | expected | ok | STT ms | decide ms | TTS+save ms | server ms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| East Gate | hi | इस्ट गेट पे हूँ। | groq+rules | instruct | s1 | instruct s1 | ✅ | 301 | 2430 | 268 | 3000 |
| ack | hi | हाँ, समझा। | groq+rules | ack | s1 | ack s1 | ✅ | 551 | 648 | 514 | 1715 |
| repeat | hi | फिर से बोलो। | groq+rules | repeat | s1 | repeat s1 | ✅ | 546 | 442 | 353 | 1341 |
| correction | hi | इस्ट केट नहीं, अमुल के सामने हूँ. | groq+rules | instruct | s3 | instruct s3 | ✅ | 370 | 927 | 643 | 1941 |
| arrived | hi | पहुंच कया। | groq+rules | arrived | None | arrived None | ✅ | 306 | 478 | 811 | 1597 |
| already at Amul | hi | मैंन अलरेड़ी अमुल के सामने हूँ। | groq+rules | instruct | s3 | instruct s3 | ✅ | 573 | 714 | 244 | 1532 |
| destination only | hi | मुझे अमुल जाना है। | groq+rules | clarify | None | clarify None | ✅ | 330 | 631 | 299 | 1261 |
| negated | hi | अमुल दिख नहीं रहा। | groq+rules | clarify | None | clarify None | ✅ | 341 | 1617 | 270 | 2229 |
| vague | hi | स्टेशन के पास हूँ. | groq+rules | clarify | None | clarify None | ✅ | 299 | 748 | 297 | 1345 |
| paraphrase | hi | भाई मैं वो अमुल वाली दुकान के बिलकुल सामने ख़दा हूँ। | groq+rules | instruct | s3 | instruct s3 | ✅ | 721 | 732 | 243 | 1696 |
| Marathi | mr | मी अमुलच्या समोर उभा आहे। | groq+rules | instruct | s3 | instruct s3 | ✅ | 331 | 974 | 738 | 2044 |
| English | en | I'm standing at the east gate of the station. | groq+rules | instruct | s1 | instruct s1 | ✅ | 319 | 2405 | 251 | 2975 |
| flyover closed | hi | Fly over Bandhay | groq+rules | handoff_offer | None | handoff_offer None | ✅ | 313 | 1406 | 297 | 2017 |
| noisy correction (noise 3 dB) | hi | इस्ट केट नहीं अमल के सामने हुई। | groq+rules | instruct | s3 | instruct|clarify s3|None | ✅ | 314 | 637 | 300 | 1252 |

### Order GK-2077 (second route: duplicate shop, blocked lane)

| case | lang | heard (STT) | engine | action | step | expected | ok | STT ms | decide ms | TTS+save ms | server ms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| duplicate Apollo | hi | Apollo Medical के सामने हूँ. | groq+rules | clarify | None | clarify None | ✅ | 421 | 844 | 278 | 1544 |
| which Apollo | hi | स्कूल के बगल वाला | groq+rules | instruct | s4 | instruct s4 | ✅ | 302 | 832 | 621 | 1756 |
| bus depot | hi | बस डिपो पे खड़ा हूँ। | groq+rules | instruct | s1 | instruct s1 | ✅ | 328 | 743 | 299 | 1372 |
| lane closed | hi | मार्केट गाली बैंड है। | groq+rules | instruct | s5 | instruct s5 | ✅ | 302 | 926 | 317 | 1546 |
| other route's landmark | hi | अमुल के सामने हूँ. | groq+rules | clarify | None | clarify|handoff_offer|offer_choices None | ✅ | 311 | 1276 | 788 | 2378 |
