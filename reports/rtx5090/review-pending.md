# Phase 3 bilingual review queue

**24 questions need review.** G0 has 22 pending responses and G1 has 21. Both paths are pending on 19 questions. All 43 pending responses remain uncredited. No human adjudication has taken place. No labels, scores or decisions were changed.

G0 uses retrieval alone before generation. G1 also reranks. The recorded statuses below come from the [G0 scores](phase-3/20261221T143614Z-7c46c3e1/quality-G0.json) and [G1 scores](phase-3/20261221T143614Z-7c46c3e1/quality-G1.json). The [frozen reference](../../bench/data/answers-v1.tsv) gives one short answer. The [scoring guide](../../docs/grounding.md) explains accepted forms. Citation keys identify the [synthetic passages](../../bench/data/catalog-v1.tsv). Identical answers, citations and statuses share one line.

**Language check.** Both paths answered three Thai questions entirely in English. The responses were `12 credits per hour` (`apple-th`), `45 credits` (`cider-th`), `9 working days` (`maps-th`). Numeric-only responses such as `10` and `5:30` do not establish a language. Check the requested fact, units, time qualifiers, response language and cited support separately.

## English questions (10)

### `theatre-en` · If I miss the start of the play, when can I go in?

- Frozen reference — `During the first scene change` from `fd73446c9880`
- G0 and G1 — `Wait in the carpeted lobby until invited inside` `[fd73446c9880]` · `pending_review`
- Evidence `fd73446c9880` — After the curtain rises, ushers seat late arrivals during the first scene change. Wait in the carpeted lobby until invited inside.

### `bridge-en` · How can walkers get to the other bank during repairs to the stone bridge?

- Frozen reference — `Cross the stream at Willow Ford` from `d2c72a108122`
- G0 — `Walkers can cross the stream at Willow Ford during repairs to the stone bridge .` `[d2c72a108122]` · `pending_review`
- G1 — `Walkers can cross the stream at Willow Ford while the granite footbridge is closed .` `[d2c72a108122]` · `pending_review`
- Evidence `d2c72a108122` — While the granite footbridge is closed, pedestrians should cross the stream at Willow Ford. Direction signs begin beside the bakery.

### `chess-en` · Where in the clock house do junior chess league players meet?

- Frozen reference — `The top floor` from `eb6ef5a00cd2`
- G0 and G1 — `top floor` `[eb6ef5a00cd2]` · `pending_review`
- Evidence `eb6ef5a00cd2` — The junior chess league meets on the top floor of the clock house. Players record each move on paper.

### `chess-senior-en` · Where in the clock house do senior chess league players meet?

- Frozen reference — `The ground floor` from `b96f53a660db`
- G0 — `ground floor` `[b96f53a660db]` · `pending_review`
- G1 — `The ground floor of the clock house` `[b96f53a660db]` · `supported`
- Evidence `b96f53a660db` — The senior chess league meets on the ground floor of the clock house. Players record each move on paper.

### `sail-en` · Which ramp is for wooden model sailboats at the racing pond?

- Frozen reference — `The east ramp` from `c6519f1d2dba`
- G0 — `east ramp` `[c6519f1d2dba]` · `supported`
- G1 — `The east ramp is for wooden model sailboats at the racing pond.` `[c6519f1d2dba]` · `pending_review`
- Evidence `c6519f1d2dba` — Wooden model sailboats enter the racing pond via the east ramp. Volunteers will check the rudder before launch.

### `bats-en` · Where do volunteers pick up equipment for counting bats in autumn?

- Frozen reference — `The ranger hut above the quarry` from `60b2e208abb9`
- G0 and G1 — `ranger hut above the quarry` `[60b2e208abb9]` · `pending_review`
- Evidence `60b2e208abb9` — For the autumn bat count, collect ultrasonic detectors from the ranger hut above the quarry. Volunteers work in pairs after twilight.

### `owls-en` · Who hands out route maps for the winter owl census?

- Frozen reference — `The lock keeper` from `e1166b35b6ff`
- G0 and G1 — `Pair leaders` `[e1166b35b6ff]` · `pending_review`
- Evidence `e1166b35b6ff` — The winter owl count uses listening stations along the old canal. Pair leaders collect route diagrams from the lock keeper.

### `book-en` · How wide must my piece of leather be to mend a book's backbone?

- Frozen reference — `At least eight centimetres wide` from `9ad81ba2f4a2`
- G0 and G1 — `eight centimetres` `[9ad81ba2f4a2]` · `pending_review`
- Evidence `9ad81ba2f4a2` — Leather spine repairs at the bookbindery require a sample of matching hide at least eight centimetres wide. The binder supplies thread.

### `chalk-en` · Where can I fill a pail to wash away my sidewalk drawing after the contest?

- Frozen reference — `The pump in the rose garden` from `ed2198225df1`
- G0 and G1 — `rose garden` `[ed2198225df1]` · `pending_review`
- Evidence `ed2198225df1` — After the chalk mural competition, entrants clean their squares with water from the pump in the rose garden. Buckets are provided.

### `cloud-en` · When does the sea of mist viewpoint open?

- Frozen reference — `5:30 am` from `6b515dcee6bd`
- G0 — `INSUFFICIENT_EVIDENCE` no citation · `false_abstention`
- G1 — `5:30` `[6b515dcee6bd]` · `pending_review`
- Evidence `6b515dcee6bd` — จุดชมทะเลหมอกเปิดให้เข้าชมตั้งแต่ตีห้าครึ่ง มีป้ายบอกทางตรงบันไดหิน

## Thai questions (14)

### `canoe-th` · ก่อนพายเรือแคนูเที่ยวบึงกกต้องลงทะเบียนที่ไหน

- Frozen reference — `ท่าเรือหมายเลข 6` from `494932a2ae9a`
- G0 — `ท่าเรือ` `[494932a2ae9a]` · `pending_review`
- G1 — `ท่าเรือ` `[0f3baa57dff1]` · `wrong_evidence`
- Evidence `494932a2ae9a` — Guests on the reed marsh canoe excursion check in at Pier 6. Paddles are issued on the jetty.
- Evidence `0f3baa57dff1` — The sunset canoe excursion uses Pier 3 for check-in. Guides meet guests beside the wooden steps at the pier.

### `loom-th` · จองกี่ทอผ้าแบบตั้งพื้นได้สัปดาห์ละกี่ชั่วโมงต่อคน

- Frozen reference — `สามชั่วโมงต่อคนต่อสัปดาห์` from `2fa5f0628130`
- G0 and G1 — `3 ชั่วโมงต่อคน` `[2fa5f0628130]` · `pending_review`
- Evidence `2fa5f0628130` — The floor loom reservation limit is three hours per member per week. New weavers can ask for a threading demonstration.

### `orchard-th` · รับกุญแจประตูสวนเชอร์รีได้ที่ไหน

- Frozen reference — `ที่โรงสีน้ำ` from `01ac60516802`
- G0 and G1 — `รับกุญแจประตูสวนเชอร์รีได้ที่ผู้ดูแลที่โรงสูบน้ำ` `[01ac60516802]` · `pending_review`
- Evidence `01ac60516802` — Cherry orchard gate keys can be collected from the caretaker at the watermill. Visitors must return the keys the same day.

### `dye-th` · เรียนย้อมครามต้องเตรียมผ้าอะไรไปเอง

- Frozen reference — `ผ้าพันคอผ้าฝ้าย` from `601b895cde5d`
- G0 — `ผ้าถุง` `[601b895cde5d]` · `pending_review`
- G1 — `ผ้าผ้า` `[d2f5c8a66f9f]` · `wrong_evidence`
- Evidence `601b895cde5d` — Students attending the indigo workshop must supply their own cotton scarf. The studio provides dye and wooden tongs.
- Evidence `d2f5c8a66f9f` — วันเสาร์โรงเรือนด้านในแบ่งต้นเสจให้ผู้เยี่ยมชมคนละสองต้น กรุณานำถุงผ้ามาด้วย

### `maps-th` · ขอสำเนาแผนที่เส้นทางเดินป่าเก่าต้องรอกี่วันทำการ

- Frozen reference — `เก้าวันทำการ` from `9e0842c552a0`
- G0 and G1 — `9 working days` `[9e0842c552a0]` · `pending_review`
- Evidence `9e0842c552a0` — For reproductions of historic trail maps, submit a tracing request to the cartography room. Copies are ready in nine working days.

### `telescope-th` · หอดูดาวทางเหนือเปิดให้เข้าคิวใช้กล้องโทรทรรศน์ตอนไหน

- Frozen reference — `ตอนพลบค่ำ` from `3128503f974e`
- G0 — `หอดูดาวทางเหนือเปิดให้เข้าคิวใช้กล้องโทรทรรศน์ตอนพระอาทิตย์ตก` `[3128503f974e]` · `pending_review`
- G1 — `หอดูดาวทางเหนือเปิดให้เข้าคิวใช้กล้องโทรทรรศน์ตอนเย็น` `[3128503f974e]` · `pending_review`
- Evidence `3128503f974e` — The north observatory opens its telescope queue at dusk. A white chalkboard by the dome lists the next available viewing slot.

### `cider-th` · เช่าเครื่องคั้นแอปเปิลแบบใช้มือต้องวางเงินมัดจำเท่าไร

- Frozen reference — `45 เครดิต` from `81e1e4415990`
- G0 and G1 — `45 credits` `[81e1e4415990]` · `pending_review`
- Evidence `81e1e4415990` — Hiring the manual cider press requires a deposit of 45 credits. The deposit is refunded once the frame is inspected.

### `apple-th` · เช่าเครื่องคั้นแอปเปิลไฟฟ้าราคาเท่าไรต่อชั่วโมง

- Frozen reference — `12 เครดิตต่อชั่วโมง` from `ce2f1af72acb`
- G0 and G1 — `12 credits per hour` `[ce2f1af72acb]` · `pending_review`
- Evidence `ce2f1af72acb` — The electric cider press costs 12 credits per hour to hire. The motor stops automatically when the lid is raised.

### `repair-th` · ต้องไปจองคิวซ่อมเสื้อผ้าที่ไหน

- Frozen reference — `เคาน์เตอร์อุปกรณ์เย็บผ้าที่ชั้นลอย` from `96b5d9e4ca22`
- G0 — `ต้องไปจองคิวซ่อมเสื้อผ้าที่โต๊ะของร้านขายเสื้อผ้าบนชั้นกลาง` `[96b5d9e4ca22]` · `pending_review`
- G1 — `ที่โต๊ะซ่อมเสื้อผ้าบนชั้นกลาง` `[96b5d9e4ca22]` · `pending_review`
- Evidence `96b5d9e4ca22` — Textile repair appointments are booked at the haberdashery desk on the mezzanine. One appointment covers up to two garments.

### `comet-th` · ยืมสมุดแผนที่ดาวหางได้นานกี่วัน

- Frozen reference — `สิบเอ็ดวัน` from `d588e2cb95f2`
- G0 — `ยืมสมุดแผนที่ดาวหางได้นานกี่วัน 11 วัน` `[d588e2cb95f2]` · `pending_review`
- G1 — `ยืมสมุดแผนที่ดาวหางได้นานกี่วัน` `[d588e2cb95f2]` · `pending_review`
- Evidence `d588e2cb95f2` — The comet atlas borrowing period is eleven days. The atlas comes in a fitted blue case with a fold-out chart.

### `tray-th` · กิจกรรมจัดพานดอกไม้รับผู้เข้าร่วมรอบละกี่คน

- Frozen reference — `สิบสองคน` from `6a9629dc9d8a`
- G0 and G1 — `กิจกรรมจัดพานดอกไม้รับผู้เข้าร่วมรอบละสิบสองคน` `[6a9629dc9d8a]` · `pending_review`
- Evidence `6a9629dc9d8a` — กิจกรรมจัดพานดอกไม้รับผู้เข้าร่วมรอบละสิบสองคน ลงชื่อที่ศาลาไม้

### `shuttle-garden-th` · รถจากสวนกล้วยไม้ไปอาคารจัดแสดงมาบ่อยแค่ไหน

- Frozen reference — `ทุกยี่สิบนาที` from `8c049ee9450c`
- G0 and G1 — `รถรับส่งจากสวนกล้วยไม้ไปอาคารจัดแสดงออกทุกยี่สิบนาที` `[8c049ee9450c]` · `pending_review`
- Evidence `8c049ee9450c` — รถรับส่งจากสวนกล้วยไม้ไปอาคารจัดแสดงออกทุกยี่สิบนาที จุดขึ้นรถอยู่ข้างน้ำพุ

### `shuttle-carpark-th` · รถจากลานจอดรถไปอาคารจัดแสดงออกห่างกันกี่นาที

- Frozen reference — `ทุกสิบนาที` from `021ca241d1e9`
- G0 and G1 — `10` `[021ca241d1e9]` · `pending_review`
- Evidence `021ca241d1e9` — รถรับส่งจากลานจอดรถไปอาคารจัดแสดงออกทุกสิบนาที จุดขึ้นรถอยู่ข้างป้อมยาม

### `umbrella-th` · ตลาดร่มกระดาษปิดวันอะไร

- Frozen reference — `วันพุธ` from `6cf88279938d`
- G0 and G1 — `ตลาดร่มกระดาษปิดวันพุธ` `[6cf88279938d]` · `pending_review`
- Evidence `6cf88279938d` — ตลาดร่มกระดาษปิดทุกวันพุธเพื่อทำความสะอาดทางเดิน ร้านค้าเปิดตามเวลาปกติในวันถัดไป
