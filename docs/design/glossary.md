# Glossary of plain words

The single list of words for screens, help, emails, guides and error messages, in both languages. The code uses [glossary.yaml](../../glossary/glossary.yaml), and CI fails when a word from "Never on main screens" appears outside an Advanced section.

The owner, a native speaker, reviewed and approved the Arabic on 1 January 2027.

## 1 Things

| English | العربية | Never on main screens | "What is this?" (English) | «ما هذا؟» |
|---|---|---|---|---|
| Network device | جهاز الشبكة | NAS, RADIUS client, authenticator | A router or access point that asks this system who may connect. | راوتر أو نقطة وصول تسأل هذا النظام عمّن يُسمح له بالاتصال. |
| Router | الراوتر | gateway | The box that connects your network to the internet. | الجهاز الذي يربط شبكتك بالإنترنت. |
| Access point | نقطة وصول | AP, BSSID | The device that sends out the Wi-Fi signal. | الجهاز الذي يبث إشارة الـ Wi-Fi. |
| Password for this device | كلمة مرور هذا الجهاز | shared secret | The router and this system use it to trust each other. Copy it into the router exactly. | يستخدمها الراوتر وهذا النظام ليثق كل منهما بالآخر. انسخها إلى الراوتر كما هي. |
| User | مستخدم | supplicant, principal | A person who can connect. | شخص يمكنه الاتصال. |
| Plan | باقة | profile, group policy | What members get: speed, data, time and hours. | ما يحصل عليه الأعضاء: السرعة والبيانات والوقت والساعات. |
| Speed limit | حد السرعة | rate limit, bandwidth attribute | The fastest a user can go. Example: 10 Mbps is enough for HD video. | أقصى سرعة للمستخدم. مثال: ‎10 Mbps تكفي لمشاهدة فيديو عالي الدقة. |
| Data allowance | حصة البيانات | quota, octets, volume | How much a user can download and upload before the plan reacts. 1 GB = 1000 MB. | كمية التنزيل والرفع المسموحة. ‎1 GB = 1000 MB. |
| Time allowance | حصة الوقت | Max-All-Session | How long a user can be online. Example: 2 hours per day. | مدة الاتصال المسموحة. مثال: ساعتان في اليوم. |
| Allowed hours | ساعات السماح | Login-Time | The days and hours when users can connect. | الأيام والساعات التي يمكن فيها الاتصال. |
| Devices at once | عدد الأجهزة معًا | Simultaneous-Use | How many devices one user can connect at the same time. | عدد الأجهزة التي يمكن للمستخدم وصلها في الوقت نفسه. |
| Guest voucher | قسيمة ضيف | — | A printed code that lets a guest connect. | رمز مطبوع يتيح للضيف الاتصال. |
| Guest login page | صفحة دخول الضيوف | captive portal, walled garden, UAM | The page guests see before they can use the internet. | الصفحة التي تظهر للضيوف قبل استخدام الإنترنت. |
| Sites open before login | مواقع متاحة قبل الدخول | walled garden | Pages guests need in order to log in, such as this login page. | صفحات يحتاجها الضيف لتسجيل الدخول، مثل صفحة الدخول نفسها. |
| Secure Wi-Fi (company accounts) | شبكة Wi-Fi آمنة (بحسابات الشركة) | WPA2-Enterprise, 802.1X, EAP, PEAP | Each person signs in with their own account instead of one shared password. | يدخل كل شخص بحسابه بدلًا من كلمة مرور واحدة للجميع. |
| Certificate login | الدخول بالشهادة | EAP-TLS | The device proves who it is with a small file, so nobody types a password. | يثبت الجهاز هويته بملف صغير، دون كتابة كلمة مرور. |
| Wi-Fi security certificate | شهادة أمان الـ Wi-Fi | EAP certificate, X.509 | Proves to phones that this is your real network. They ask to trust it once. | تثبت للهواتف أن هذه شبكتك الحقيقية. تطلب الهواتف الوثوق بها مرة واحدة. |
| Web page certificate | شهادة صفحة الويب | TLS/SSL certificate | Makes the lock appear in the browser. It is separate from the Wi-Fi certificate. | تُظهر علامة القفل في المتصفح. وهي منفصلة عن شهادة الـ Wi-Fi. |
| Company directory | دليل الشركة | LDAP, AD, IdP | The list of people your company already has, for example in Microsoft or Google. | قائمة الأشخاص الموجودة لدى شركتك، مثل Microsoft أو Google. |
| Connect this server to your Windows domain | ربط هذا الخادم بنطاق Windows | domain join, winbind | Needed so that people can type their Windows password on phones and Macs. | لازم ليتمكن الأشخاص من كتابة كلمة مرور Windows على الهواتف وأجهزة Mac. |
| Device address (MAC) | عنوان الجهاز (MAC) | Calling-Station-Id | A number that identifies a device, like 00:1B:63:84:45:E6. | رقم يعرّف الجهاز، مثل ‎00:1B:63:84:45:E6. |
| Private Wi-Fi address | عنوان Wi-Fi خاص | MAC randomization | Phones may hide their real address. Turn this off for your network if you want the phone to be remembered. | قد تخفي الهواتف عنوانها الحقيقي. أوقف هذه الميزة لشبكتك إذا أردت أن يتذكر النظام الهاتف. |
| Separate network for this plan | شبكة منفصلة لهذه الباقة | VLAN, tunnel attributes | Keeps groups apart, for example guests away from staff computers. | تفصل المجموعات، مثل إبعاد الضيوف عن أجهزة الموظفين. |
| Device without a password | جهاز بلا كلمة مرور | MAB, MAC authentication, headless client | A printer, camera or TV that connects by its address, because nobody can type on it. | طابعة أو كاميرا أو تلفاز يتصل بعنوانه لأنه لا يمكن الكتابة عليه. |
| Device group | مجموعة أجهزة | endpoint group, identity group | Similar devices with the same rules, for example Printers or Cameras. | أجهزة متشابهة لها القواعد نفسها، مثل الطابعات أو الكاميرات. |
| Owner | المالك | — | The person a device belongs to. A device can also have no owner. | الشخص الذي يخصه الجهاز. ويمكن أن يكون الجهاز بلا مالك. |
| Local network only (no internet) | الشبكة المحلية فقط (بلا إنترنت) | ACL, egress filter, Filter-Id | The device can reach your printers and computers but not the internet. Your router does the blocking. | يصل الجهاز إلى طابعاتك وحواسيبك دون الإنترنت. الراوتر هو الذي يمنع الإنترنت. |
| Separate network | شبكة منفصلة | VLAN | A part of your network kept apart from the rest. Your router must know its number. | جزء من شبكتك معزول عن الباقي. يجب أن يكون رقمه معرّفًا في الراوتر. |
| Usual number | الرقم المعتاد | VLAN ID | The number of a network wherever no other number is entered. | رقم الشبكة حيث لم يُدخل رقم آخر. |
| Switch | سويتش | switch, NAS | The box your network cables are plugged into. | الجهاز الذي توصل به كابلات الشبكة. |
| Desk phone | هاتف مكتب | VoIP phone, voice VLAN | A phone that uses the network cable. | هاتف يعمل عبر كابل الشبكة. |
| Home internet lines | خطوط إنترنت منزلية | PPPoE | Customers at home who connect through your network. | عملاء في منازلهم يتصلون عبر شبكتك. |
| Fixed address | عنوان ثابت | Framed-IP-Address | This customer or device always gets the same IP address. | يحصل هذا العميل أو الجهاز دائمًا على عنوان IP نفسه. |
| Special days | أيام خاصة | calendar exception | Holidays and days with other hours. | العطل والأيام ذات الساعات المختلفة. |
| Teacher (role) | معلم (دور) | scoped role | May pause the internet for their own classes, nothing else. | يمكنه إيقاف الإنترنت مؤقتًا عن فصوله فقط. |
| Room and name | الغرفة والاسم | PMS login | Hotel guests sign in with room number and last name. | يدخل نزلاء الفندق برقم الغرفة واسم العائلة. |
| Second step for VPN | خطوة ثانية لـ VPN | TOTP, 2FA | A 6-digit code from an app, typed right after the password. | رمز من 6 أرقام من تطبيق، يُكتب مباشرة بعد كلمة المرور. |
| Central log server | خادم سجلات مركزي | syslog, SIEM | One place where all your systems send their records. | مكان واحد ترسل إليه كل أنظمتك سجلاتها. |
| Personal Wi-Fi password | كلمة مرور Wi-Fi خاصة | PPSK, iPSK, DPSK, MPSK, ePSK | A Wi-Fi password that works only for this device or group. | كلمة مرور Wi-Fi تعمل لهذا الجهاز أو هذه المجموعة فقط. |
| Wi-Fi name | اسم شبكة الـ Wi-Fi | SSID, WLAN | The name people see when they choose a Wi-Fi network. | الاسم الذي يظهر عند اختيار شبكة Wi-Fi. |
| IP address range | نطاق عناوين IP | IP pool | The addresses this plan hands out. | العناوين التي توزعها هذه الباقة. |
| Site | موقع | huntgroup | A branch or building with its own routers. | فرع أو مبنى له أجهزته الخاصة. |
| Remote site connection | اتصال موقع بعيد | RadSec, RADIUS/TLS | A protected connection for branches over the internet. | اتصال محمي للفروع عبر الإنترنت. |
| Session | جلسة | accounting record | One connection, from sign-in to sign-out. | اتصال واحد من الدخول إلى الخروج. |
| Block list | قائمة الحظر | blacklist | Users and devices that can never connect. | مستخدمون وأجهزة لا يمكنها الاتصال أبدًا. |
| Prepaid | مدفوعة مسبقًا | billing profile | The user pays first, then connects. | يدفع المستخدم أولًا ثم يتصل. |
| Backup server | خادم احتياطي | HA standby, replica | A second server that answers logins if this one stops. | خادم ثانٍ يستقبل عمليات الدخول إذا توقف هذا الخادم. |
| Organization | مؤسسة | tenant | Your company, school or shop. | شركتك أو مدرستك أو متجرك. |

## 2 Actions

| English | العربية | Avoid |
|---|---|---|
| Disconnect | قطع الاتصال | CoA, Disconnect-Request, PoD, kick |
| Change speed now | تغيير السرعة الآن | CoA |
| Check device | فحص الجهاز | probe |
| Test a login | تجربة تسجيل دخول | authenticate, radtest |
| Test connection | اختبار الاتصال | bind |
| Sync now | مزامنة الآن | replicate |
| Pause / Resume | إيقاف مؤقت / استئناف | suspend |
| Disable / Enable | تعطيل / تفعيل | |
| Add 1 GB more | إضافة ‎1 GB | |
| Reset this month's usage | تصفير استهلاك هذا الشهر | |
| Extend by 7 days | تمديد 7 أيام | |
| Undo | تراجع | revert |
| Add this device | إضافة هذا الجهاز | |
| Setup instructions | خطوات الإعداد | |
| Download support bundle | تنزيل ملف الدعم | |
| Why can't this person connect? | لماذا لا يستطيع هذا الشخص الاتصال؟ | |

## 3 States

| English | العربية | Meaning |
|---|---|---|
| Online / Offline | متصل / غير متصل | |
| Active | نشط | Can connect |
| Paused | متوقف مؤقتًا | Can't connect until resumed or until a chosen date |
| Disabled | معطّل | Can't connect |
| Expired | منتهي | The account's end date has passed |
| Limit reached | انتهت الحصة | Data or time used up |
| Slowed down | سرعة مخفّضة | Limit reached, the plan slows down |
| Unused / In use / Expired | غير مستخدمة / قيد الاستخدام / منتهية | Voucher states |
| Not tested yet | لم يُختبر بعد | We can't confirm this feature for this brand |
| Not blocked yet | الإنترنت غير ممنوع بعد | The rule on the router has not been confirmed |
| Does not exist here | غير موجودة هنا | This network has no number at this site |
| Paused until … | متوقف حتى … | Internet paused for a class or group, with an end |
| Your plan has ended | انتهت باقتك | The customer reaches only the page that explains it |
| Less safe | أقل أمانًا | Works, but a safer way exists |

## 4 Rules for writing

1. Speak to one person: "your network", "you can".
2. Short sentences. One idea each. No more than about 15 words on buttons, labels and warnings.
3. Buttons say what happens: "Delete 25 users", not "OK".
4. Errors: what went wrong, then how to fix it. No codes; the technical detail is behind "Details".
5. Units: Mbps, MB and GB (1 GB = 1000 MB), hours and minutes. Never bytes, Kibit or seconds.
6. Dates in the person's local format, with the time zone when it could be misunderstood.
7. Brand and product names stay in Latin letters in Arabic text (Wi-Fi, MikroTik, Windows).
8. In Arabic use neutral wording ("يمكنك"، "اختر"), Modern Standard Arabic, and no literal translation of English idioms.
9. Technical words are allowed only under **Advanced / خيارات متقدمة**, with one plain sentence next to them.

## 5 Words allowed only under Advanced, with their explanation

| Word | English | العربية |
|---|---|---|
| RADIUS | The language routers use to ask who may connect. | اللغة التي تسأل بها أجهزة الراوتر عمّن يُسمح له بالاتصال. |
| EAP, PEAP, TTLS | Ways of checking a password safely over Wi-Fi. | طرق للتحقق من كلمة المرور بأمان عبر الـ Wi-Fi. |
| EAP-TLS | Signing in with a certificate instead of a password. | الدخول بشهادة بدلًا من كلمة المرور. |
| TEAP | A newer method for Windows. Experimental here. | طريقة أحدث لأجهزة Windows. تجريبية هنا. |
| NAS | The technical name for a network device. | الاسم التقني لجهاز الشبكة. |
| VSA | An extra setting that only one brand understands. | إعداد إضافي تفهمه علامة تجارية واحدة فقط. |
| CoA | The message that changes or ends a connection. | رسالة تغيّر الاتصال أو تنهيه. |
| VLAN ID | The number of a separate network, set in your router. | رقم الشبكة المنفصلة كما هو في الراوتر. |
| Realm | The part after @ in a user name. | الجزء بعد علامة @ في اسم المستخدم. |
| Message-Authenticator | A seal that shows an answer was not forged. | ختم يثبت أن الرد غير مزوّر. |

## 6 Error message examples

| Situation | English | العربية |
|---|---|---|
| Wrong router password | The router reached us, but its password doesn't match. Copy the password again and paste it into the router without spaces. | وصل إلينا الراوتر لكن كلمة مروره غير متطابقة. انسخ كلمة المرور من جديد والصقها في الراوتر دون مسافات. |
| Directory not reachable | We can't reach your company directory. Check that the server name is right and that it is switched on. Then choose Test connection. | لا يمكننا الوصول إلى دليل الشركة. تأكد من صحة اسم الخادم ومن أنه يعمل، ثم اختر «اختبار الاتصال». |
| User name exists | Someone already has the user name "sara". Try "sara2", or open the existing user. | اسم المستخدم «sara» مستخدم بالفعل. جرّب «sara2» أو افتح المستخدم الموجود. |
| Change could not be applied | We couldn't apply this change, so we put everything back as it was. Nobody was disconnected. | تعذر تطبيق هذا التغيير، فأعدنا كل شيء كما كان. لم ينقطع اتصال أحد. |
| Delete 25 users | Delete 25 users? They will be signed out and can no longer connect. | هل تريد حذف 25 مستخدمًا؟ سينقطع اتصالهم ولن يتمكنوا من الاتصال مجددًا. |
