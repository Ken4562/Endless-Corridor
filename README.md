# 地牢探索 Dungeon Crawler（原型）

即時制像素風 Roguelike：每次開局隨機生成地圖，選擇職業、撿武器，進入房間後門會鎖上，
清光怪物才能繼續前進；找到傳送門往更深的樓層走，死亡後依分數登上排行榜。

**Roguelike 元素**
- **天賦三選一**：每次走進傳送門，從 3 個選項選 1 個：其中 1 個是「遺物」，其餘是數值天賦（13 種，可疊加）。
  不滿意可以**重抽**（花金幣，每次漲價 50%），或**跳過**拿一筆金幣
- **遺物（觸發型天賦）**：10 種、4 個流派，最多帶 5 個，滿了要拿新的就得丟掉一個。
  遺物不是加數值，而是「發生某件事時做某件事」，例如擊殺時放連鎖閃電、暴擊時迸出飛刀。
  同流派湊滿 2 個會**共鳴**，得到額外效果
- **房間變異規則**（第 3 層起）：戰鬥房間有 40% 機率套上一條規則——黑暗房、沼澤房、鏡像房、限時房
- **事件房**：第 4、9、14… 層的商店換成事件房，隨機出現**惡魔祭壇**（用最大 HP 換遺物、力量或詛咒武器）
  或**賭博商人**（花金幣開神秘箱，可能大賺，也可能開出擬態怪）
- **商店**：第 2、7、12… 層有商人，用金幣買藥水、武器、神秘天賦
- **Boss**：每 5 層是 Boss 層，兩隻 Boss 輪流出現：第 5、15… 層是**深淵炎魔**（近身彈幕、衝撞），
  第 10、20… 層是**死靈法師**（保持距離、召喚亡者、骨刺、瞬移，第二階段會吸收手下回血）。打倒後掉落稀有武器（有機率是傳說）
- **武器稀有度與升星**：武器分普通 / 精良 / 稀有 / 傳說，傷害倍率 ×1.0 / ×1.5 / ×2.2 / ×3.2，
  越深層越容易掉高稀有度，但傳說最多只有 10%。撿到和手上同種類、同稀有度的武器會拿來**升星**：
  1→2→3 把升一星，每星傷害 +25%，最多 3 星；滿星後重複的武器會分解成金幣
- **局外成長**：死亡時依分數獲得靈魂石，在主選單「局外強化」永久提升初始能力
- **永久死亡**：死了就從第 1 層重來（存檔只用來暫時離開遊戲）

## 執行

```bash
pip install -r requirements.txt
python main.py
```

自動化測試（不開視窗）：`python tests/smoke_test.py`，加上資料夾參數會另外輸出各畫面截圖。

## 操作

| 按鍵 | 功能 |
|---|---|
| WASD / 方向鍵 | 移動（可斜走） |
| 滑鼠 | 瞄準 |
| 左鍵（按住） | 攻擊 |
| 空白 / 右鍵 | 職業技能 |
| Q | 切換武器（最多帶 2 把） |
| E | 撿起地上的武器（滿了會交換，同種類會升星）／購買商品／簽契約／開神秘箱／使用傳送門 |
| 1~4 | 天賦選擇畫面直接選第幾個 |
| R / X | 天賦選擇畫面：重抽（花金幣）／跳過（拿金幣） |
| F5 / F9 | 存檔 / 讀檔（3 個槽位） |
| F11 | 切換全螢幕（暫停選單也可以切換；設定會記住，下次開遊戲沿用） |
| M / - / = | 音樂開關 / 音樂音量 -10% / +10% |
| N | 音效開關（暫停選單也可以切換音樂、音效；設定會記住） |
| Esc | 暫停選單 |

藥水與金幣走過去會自動撿起。

## 檔案結構

| 檔案 | 內容 |
|---|---|
| `main.py` | 程式進入點、主迴圈（固定 60 FPS，用 dt 計算移動） |
| `config.py` | 尺寸、顏色、路徑等常數 |
| `game.py` | 狀態機（選單／遊戲中／暫停／存讀檔／結算／排行榜）、每幀更新、房間鎖門 |
| `renderer.py` | 所有畫面繪製：低解析度畫布放大 3 倍做出像素風、HUD、小地圖 |
| `sprites.py` | 圖片管理：從素材包大圖依 `tile_list` 座標切圖、角色動畫影格、翻轉 / 放大 / 變色快取 |
| `assets/0x72/` | 美術素材（見下方「素材來源」） |
| `assets/fonts/` | 像素字型 俐方體 11 號 |
| `assets/music/` | 背景音樂（4 首，見下方「素材來源」） |
| `music.py` | 背景音樂：依畫面挑曲子（主選單 / 地牢 / 各 Boss）、淡入淡出、音量與靜音 |
| `sfx.py` | 音效：名稱 → 檔案與音量的對照表、同一音效的最短間隔（避免噪音） |
| `assets/sfx/` | 音效（49 個 wav，見下方「素材來源」） |
| `dungeon.py` | 地圖資料結構、隨機房間 + 走廊生成、門、木箱 |
| `pathfinding.py` | BFS 與 A* |
| `los.py` | Bresenham 直線視線判定 |
| `entity.py` | `Entity`、`Character` 基底類別（含牆壁碰撞）與存檔用的類別註冊表 |
| `player.py` | `Player` 與 `Warrior` / `Mage` / `Rogue` |
| `monsters.py` | `Monster` AI 與各種怪物 |
| `boss.py` | `Boss` 框架（階段、招式狀態機）、深淵炎魔、死靈法師 |
| `talents.py` | 13 種數值天賦、選擇畫面的抽選（天賦 + 遺物） |
| `relics.py` | 觸發系統的 5 個勾點、10 種遺物、4 個流派與共鳴 |
| `events.py` | 事件房：惡魔祭壇（契約）、賭博商人（神秘箱） |
| `meta.py` | 局外成長（靈魂石、永久強化，存在 `profile.json`） |
| `weapons.py` | 武器類別 |
| `projectiles.py` | 子彈類別 |
| `items.py` | 藥水、金幣 |
| `effects.py` | 粒子、揮砍、圓環、傷害數字等特效 |
| `spawner.py` | 依樓層深度放置怪物、Boss、商店 / 事件房、房間變異規則、房間清空獎勵 |
| `save_system.py` | JSON 存檔 / 讀檔 |
| `leaderboard.py` | 排行榜（前 10 名） |

## 類別繼承

```
Entity                              座標、update()、draw()、to_dict()/from_dict()
├── Character                       HP、移動與牆壁碰撞、take_damage()、deal_damage()、擊退
│   ├── Player                      MP、武器欄、use_skill() → cast_skill()
│   │   ├── Warrior                 旋風斬（範圍傷害＋擋子彈）；防禦 1
│   │   ├── Mage                    奧術新星（12 顆火球）；MP 回復快
│   │   └── Rogue                   暗影衝刺；覆寫 do_move()（衝刺）
│   └── Monster                     think() AI、repath()（BFS / A*）、on_death()
│       ├── Goblin                  BFS，速度快
│       ├── Slime                   BFS，覆寫 on_death() 分裂
│       │   └── SmallSlime          不再分裂
│       ├── Orc                     A*，近戰強
│       ├── SkeletonArcher          A*，覆寫 think()：保持距離、有視線就射箭；遠程怪，沼澤不減速
│       ├── Ogre                    A*，覆寫 think()：定期放震波彈
│       ├── Zombie                  死靈法師召喚的殭屍
│       ├── Mimic                   神秘箱開出的擬態怪，覆寫 current_image()、on_death()（掉金幣）
│       └── Boss                    階段切換、招式狀態機（do_<狀態>()）、減少擊退
│           ├── DemonLord          環形彈幕、扇形連射、衝撞 →（第二階段）螺旋彈幕、召喚
│           └── Necromancer        追蹤骷髏、骨刺、喚醒亡者、瞬移 →（第二階段）吸取手下回血
├── Item                            on_pickup()
│   ├── Consumable                  走過去自動使用 → apply()
│   │   └── HealthPotion
│   │       └── ManaPotion
│   ├── Gold                        覆寫 update()：磁吸
│   ├── ShopItem                    商品：包著另一個道具或天賦，buy() 扣金幣
│   │   ├── DemonDeal               惡魔契約：覆寫 buy()，扣最大 HP
│   │   └── GambleBox               神秘箱：覆寫 buy()，抽獎，可重複開
│   ├── Merchant                    商人 NPC
│   │   ├── DemonNPC
│   │   └── Gambler
│   └── Weapon                      try_fire() → fire()、稀有度、MP 消耗、詛咒
│       ├── MeleeWeapon             扇形揮砍、可打掉子彈
│       │   └── Sword
│       └── RangedWeapon            發射 projectile_cls
│           ├── Bow
│           │   └── TripleBow       一次三發
│           ├── Daggers
│           └── Staff               消耗 MP 的火球
└── Projectile                      飛行、撞牆、命中
    ├── Arrow
    │   └── EnemyArrow
    ├── Knife
    ├── Fireball                    覆寫 hit()/hit_wall()：爆炸範圍傷害
    ├── Orb
    ├── Skull                       覆寫 update()：追蹤玩家
    ├── SwordWave                   遺物「劍氣」，穿透
    └── TimedBlast                  覆寫 update()：不飛行，延遲後爆炸
        ├── Bomb                    遺物「殘影炸彈」
        └── BoneSpike               死靈法師的骨刺（先出預警圈）

Effect（不存檔的特效）→ Particle / Slash / Ring / Lightning / Beam / FloatingText
Talent（數值天賦，覆寫 apply()）→ Fury / Swift / Vitality / MultiShot / Piercing / Vampire / Phoenix …
Relic（遺物，覆寫 5 個勾點中需要的幾個）→ ChainLightning / CorpseBlast / Bloodlust / Ecstasy / Rhythm …
```

多型的例子：主程式只呼叫 `player.use_skill()`、`monster.think()`、`weapon.fire()`、`projectile.hit()`、`entity.draw()`，
實際行為由各子類別決定。

## 演算法說明

**地圖生成（`dungeon.py`）**：隨機嘗試放置房間，與既有房間距離太近就丟棄；每放一個新房間就以 3 格寬的 L 形走廊
連接上一個房間，保證全部連通；再多加幾條走廊形成迴圈。房間外圍一圈中屬於走廊的格子記為「門」。
較大的房間會放木箱當障礙物，每放一個都用 BFS 檢查地圖仍然全部連通，否則撤回。
每層的種子 = `開局種子 × 100 + 層數`，同一種子必定產生同一張地圖。

**即時制中的尋路（`monsters.py`）**：角色在像素座標上自由移動，但尋路在「格子」上做——
怪物每 0.35 秒用 BFS 或 A* 算一次從自己所在格子到玩家所在格子的路徑，然後朝下一格的中心平滑移動。
離玩家很近且中間沒有障礙物時就直接走過去。

**BFS vs A\***：在四方向、每步成本相同的格子地圖上兩者都保證最短路徑；
測試中平均每次尋路 BFS 展開約 470 格，A\*（曼哈頓距離啟發）約 80 格。

**房間鎖門（`game.py`）**：玩家走進還有怪物的房間時，把該房間的門格子改成不可通行並喚醒怪物；
房間怪物全滅後開門並掉落獎勵。

**Boss 狀態機（`boss.py`）**：Boss 的 `state` 決定每幀呼叫哪個 `do_<state>()`；空檔（idle）結束時
從目前階段的招式表隨機挑一招（不連續重複）。衝撞前有 0.6～0.8 秒預警線，撞牆會暈眩，是反擊的時機。

**天賦（`talents.py`）**：每個天賦是一個類別，`apply()` 修改玩家的數值欄位（傷害倍率、射擊數、穿透數…），
武器與子彈在發射 / 命中時讀取這些欄位，所以效果能自然疊加，也能直接存檔。

**觸發系統與遺物（`relics.py`）**：玩家身上有 5 個「勾點」，事情發生時呼叫 `player.trigger(勾點, ...)`，
它再依序呼叫每個遺物的同名方法（沒覆寫的遺物什麼都不做，這就是多型）：

| 勾點 | 在哪裡觸發 |
|---|---|
| `on_hit` | `Player.deal_damage()`：所有攻擊（近戰、子彈、火球、技能）都經過這裡 |
| `on_crit` | 同上，判定暴擊時 |
| `on_kill` | `Game.kill_monster()` |
| `on_skill` | `Player.use_skill()` 施放成功時 |
| `on_room_clear` | `Game.clear_room()` |

遺物自己造成的傷害用 `deal_damage(..., proc=False)`，不會再觸發 `on_hit` / `on_crit`，所以不會出現
「命中 → 飛刀 → 命中 → 飛刀……」的無限連鎖。擊殺例外：屍爆炸死的敵人仍算擊殺，可以連環引爆，這是刻意的設計。

| 流派 | 遺物（觸發條件：效果） | 共鳴（同流派 2 個） |
|---|---|---|
| 擊殺流 | 連鎖閃電（擊殺：40% 閃電跳 3 次）、屍爆（擊殺：敵人爆炸）、嗜血（擊殺：攻速 +15%，疊 3 層） | 擊殺回 1 HP |
| 暴擊流 | 狂喜（暴擊：技能冷卻 -0.4 秒）、致命節奏（命中 6 次：下一擊必暴擊）、碎星（暴擊：迸出 3 把飛刀） | 暴擊傷害 2 → 2.5 倍 |
| 技能流 | 殘影炸彈（技能：原地留炸彈）、劍氣（技能：4 秒內攻擊多射穿透劍氣） | 技能冷卻 -20% |
| 金幣流 | 戰利品（清房：金幣加倍，但下個房間多 2 隻怪）、利息（清房：拿持有金幣的 10%） | 金幣 +30% |

遺物的傷害以 `max(6, 武器傷害) × 攻擊倍率` 為基準，跟著裝備成長，後期不會沒用。

**房間變異規則（`spawner.py`、`game.py`）**：第 3 層起，每個戰鬥房間有 40% 機率套上規則，進房時才揭曉，
門鎖著的期間生效：

| 規則 | 做法 |
|---|---|
| 黑暗房 | 畫面蓋上一層黑色，只在玩家身邊挖一個漸層的洞（子彈畫在黑暗上面，才躲得掉） |
| 沼澤房 | `Game.terrain_mult()`：玩家與近戰怪速度 ×0.55；`ranged = True` 的怪物（骷髏弓手）不受影響 |
| 鏡像房 | 移動輸入的上下左右都反轉（滑鼠瞄準不變） |
| 限時房 | 怪物多 50%，撐過 20 秒剩下的怪物就消散（不給經驗），房間算通過 |

**事件房（`events.py`）**：`DemonDeal`、`GambleBox` 都是 `ShopItem` 的子類別，覆寫 `buy()`、`price_label()`、
`action_text()`，所以 `Game.interact()` 和畫面完全不用知道它們跟一般商品的差別。
神秘箱的開箱結果是一個加權抽獎表，每種結果對應一個 `win_<結果>()` 方法。

| 箱子 | 價格 | 結果機率 |
|---|---|---|
| 小 | 15 + 5×層數 | 空 30%、金幣 ×1.6 25%、藥水 25%、天賦 10%、擬態怪 10% |
| 中 | 35 + 10×層數 | 空 20%、金幣 ×2 20%、武器 25%、天賦 20%、擬態怪 15% |
| 大 | 70 + 15×層數 | 空 20%、金幣 ×2.5 20%、遺物 25%、傳說武器 15%、擬態怪 20% |

惡魔契約：血之契約（最大 HP -6 → 3 選 1 遺物）、力量契約（-5 → 傷害 +30%）、
詛咒契約（-4 → 詛咒的傳說武器：傷害 ×1.6，但帶著時有「流血 / 脆弱 / 窮困」其中一種副作用，而且丟不掉）。

**分數**：`層數 × 100 + 擊殺 × 10 + 金幣 + (等級 − 1) × 50`；靈魂石 = 分數 ÷ 40。

## 素材來源

| 素材 | 作者 / 來源 | 授權 |
|---|---|---|
| 16x16 DungeonTileset II v1.7（角色、怪物、武器、地圖圖塊、道具） | 0x72 — https://0x72.itch.io/dungeontileset-ii | CC0 1.0（可自由使用，不強制署名） |
| 俐方體 11 號 Cubic 11（介面字型） | ACh-K — https://github.com/ACh-K/Cubic-11 | SIL Open Font License 1.1（授權全文：`assets/fonts/OFL.txt`） |
| 音效（從 512 個中挑出 49 個） | Juhani Junkala（SubspaceAudio）「The Essential Retro Video Game Sound Effects Collection [512 sounds]」— https://opengameart.org/content/512-sound-effects-8-bit-style | CC0 1.0 |
| 背景音樂：主選單「8-bit - Truth」 | HydroGene — https://opengameart.org/content/8-bit-truth | CC0 1.0 |
| 背景音樂：地牢「8-bit - The Quiet Spy」 | HydroGene — https://opengameart.org/content/8-bit-the-quiet-spy | CC0 1.0 |
| 背景音樂：深淵炎魔「8-bit Danger!! Strong Boss」 | HydroGene — https://opengameart.org/content/8-bit-danger-strong-boss | CC0 1.0 |
| 背景音樂：死靈法師「8-bit - Infinite Darkness」 | HydroGene — https://opengameart.org/content/8-bit-infinite-darkness | CC0 1.0 |

火球、Boss 彈幕、天賦星星、準心與所有特效為本專案程式繪製。
CC0 雖然不要求署名，報告與 Demo 中仍建議註明素材來源。

## 可延伸方向

- 換成其他素材包：只要改 `sprites.py` 的大圖與座標表，以及各類別的 `anim_name` / `tier_sprites`
- 更多 Boss（繼承 `Boss`，只要寫招式方法）、陷阱
- 更多遺物（繼承 `Relic`，覆寫需要的勾點）、更多變異規則
- 怪物攻擊前的預警動作、更多武器（散彈、雷射）
