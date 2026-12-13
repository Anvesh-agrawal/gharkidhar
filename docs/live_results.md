# Live provider check

Run: 2026-12-11 16:54. Rider audio is **ElevenLabs-synthesised speech** (not a human voice); noise is synthetic broadband + 70 Hz rumble.

**19/19 turns matched the expected decision.** Server time per voice turn (STT + decide + TTS + save): median 1248 ms, max 2368 ms (add network + playback start on the phone).

Providers: customer STT `elevenlabs:scribe_v1`, rider STT `groq:whisper-large-v3`, language model `openai/gpt-oss-120b`, TTS `eleven_flash_v2_5`, storage `local`.

**Customer recording → Scribe** (1491 ms): Station के East Gate पर हो तो Station Road Flyover से West Side आओ। West Gate के बाहर Amul है। Amul की तरफ मुंह करके खड़े हो तो left वाली गली में तीसरा घर मेरा है।
**Groq draft** (2143 ms): s1 l1→l2:  Station Road Flyover se West Side aao | s2 l2→l3:  West Gate ke bahar Amul hai | s3 l3→home: Amul ki taraf muh karke left wali gali mein teesra ghar mera hai
**Spoken correction** heard as “तीसरा नहीं, चौथा खार।” → pending on s3: left wali gali mein chautha ghar mera hai
**Published** rev 1

### Order GK-1042 (railway route, recorded + corrected above)

| case | lang | heard (STT) | engine | action | step | expected | ok | STT ms | decide ms | TTS+save ms | server ms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| East Gate | hi | इस्ट गेट पे हूँ। | groq+rules | instruct | s1 | instruct s1 | Pass | 396 | 1247 | 714 | 2358 |
| ack | hi | हान समझा | groq+rules | ack | s1 | ack s1 | Pass | 385 | 647 | 2 | 1035 |
| repeat | hi | फीर से बोलो। | groq+rules | repeat | s1 | repeat s1 | Pass | 328 | 661 | 2 | 992 |
| correction | hi | इस्ट गेट नहीं, अमुल के सामने हूँ। | groq+rules | instruct | s3 | instruct s3 | Pass | 484 | 665 | 467 | 1617 |
| arrived | hi | पहुंच केया | groq+rules | arrived | None | arrived None | Pass | 438 | 367 | 2 | 809 |
| already at Amul | hi | मैंन अलरेड़ी अमुल के सामने हूँ। | groq+rules | instruct | s3 | instruct s3 | Pass | 370 | 775 | 2 | 1147 |
| destination only | hi | मुझे अमुल जाना है। | groq+rules | clarify | None | clarify None | Pass | 343 | 824 | 3 | 1171 |
| negated | hi | अमुल दिख नहीं रहा। | groq+rules | clarify | None | clarify None | Pass | 386 | 459 | 402 | 1247 |
| vague | hi | स्टेशन के पास हूँ. | groq+rules | clarify | None | clarify None | Pass | 335 | 399 | 934 | 1668 |
| paraphrase | hi | भाई मैं वो अमुल वाली दुकान के बिलकुल सामने ख़दा हूँ। | groq+rules | instruct | s3 | instruct s3 | Pass | 481 | 728 | 2 | 1211 |
| Marathi | mr | मियमूल अच्छिया समोर उभा आहे। | groq+rules | instruct | s3 | instruct s3 | Pass | 447 | 1904 | 2 | 2354 |
| English | en | I'm standing at the east gate of the station. | groq+rules | instruct | s1 | instruct s1 | Pass | 355 | 520 | 516 | 1392 |
| flyover closed | hi | flyover band hair. | groq+rules | handoff_offer | None | handoff_offer None | Pass | 346 | 902 | 4 | 1253 |
| noisy correction (noise 3 dB) | hi | इस्ट गेट नहीं, अमुल के सामने होई। | groq+rules | instruct | s3 | instruct|clarify s3|None | Pass | 392 | 1973 | 2 | 2368 |

### Order GK-2077 (second route: duplicate shop, blocked lane)

| case | lang | heard (STT) | engine | action | step | expected | ok | STT ms | decide ms | TTS+save ms | server ms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| duplicate Apollo | hi | Apollo Medical के सामने हूँ. | groq+rules | clarify | None | clarify None | Pass | 381 | 1316 | 3 | 1700 |
| which Apollo | hi | स्कूल के बगल वाला | groq+rules | instruct | s4 | instruct s4 | Pass | 383 | 969 | 2 | 1356 |
| bus depot | hi | बस डीपो पे ख़दा हूँ। | groq+rules | instruct | s1 | instruct s1 | Pass | 390 | 855 | 2 | 1248 |
| lane closed | hi | मार्केट गाली बैंड है। | groq+rules | instruct | s5 | instruct s5 | Pass | 462 | 731 | 3 | 1197 |
| other route's landmark | hi | अमुल के सामने हूँ। | groq+rules | clarify | None | clarify|handoff_offer|offer_choices None | Pass | 344 | 780 | 2 | 1128 |
