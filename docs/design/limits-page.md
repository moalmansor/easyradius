# Text of the page "What this system can and can't do"

Built in Phase 2 at `/help/limits`, and checked again in Phase 7. A native speaker reviews the Arabic together with the glossary. The texts live in the section `can` of [en](../../frontend/src/locales/en/ui.json) and [ar](../../frontend/src/locales/ar/ui.json); this is a copy for reading.

Sentences about data allowances, network numbers, our guides for the router, API keys and the sales page return in the phase that builds them (3, 5a and 5b).

## English

An honest list, so that you don't wait for something that another box has to do.

**What it does**

- **Decides who may connect,** how fast, at which hours and with how many devices.
- **Tells your router** what each person may have. The router then does it.
- **Records** who signed in, when, and why a sign-in was refused.

**What your router must do**

- **Give out addresses and names.** Wi-Fi addresses (DHCP) and website names (DNS) come from your router, not from here.
- **Have separate networks ready.** If staff and guests should be apart, you create both networks on the router.
- **Block the internet for a network.** Put cameras in their own network. One rule in the router keeps them off the internet.
- **Let printers and screens be found** from another network. This is a setting of the router, often called mDNS or Bonjour.
- **Measure speed and data.** Limits and numbers are only as exact as your router's reports.

**What it can't do**

- **Block websites or filter content.** Schools often must do this by law. A DNS filter service, a firewall with a web filter, or a filter in your router does it. Set it for the students' network. Personal logins here help: you see who used the network and when, but not which pages.
- **Send monthly invoices, remind people to pay, or manage resellers.** A billing program does this better. A later update lets such a program create, extend and pause customers here by itself. Until then, it can give you a file for “Import users”.
- **Check devices for viruses or missing updates.** Use your antivirus or device management.
- **Set up access points or change their channels.** Use the maker's app.
- **Recognize every phone again.** Phones change their address on purpose. Ask people to turn off “private address” for your Wi-Fi if they must be recognized.

**Good to know**

- **A change works from the next sign-in on.** Who is connected now keeps the old speed until then.
- **Company laptops with Windows 11** should sign in with a certificate. Google Workspace accounts need another login method. Both come with a later update.
- **If this server is off,** your router decides what happens to new sign-ins. Each router's page shows “If this server can't be reached”.

## العربية

قائمة صريحة، حتى لا تنتظر شيئًا هو من مهمة جهاز آخر.

**ما الذي يفعله**

- **يقرر من يمكنه الاتصال،** وبأي سرعة، وفي أي ساعات، وبكم جهاز.
- **يخبر الراوتر** بما يحق لكل شخص، ثم ينفذه الراوتر.
- **يسجل** من دخل ومتى، ولماذا رُفض الدخول.

**ما الذي يجب أن يفعله الراوتر**

- **توزيع العناوين والأسماء.** عناوين الـ Wi-Fi ‏(DHCP) وأسماء المواقع (DNS) تأتي من الراوتر، لا من هنا.
- **تجهيز الشبكات المنفصلة.** إذا أردت فصل الموظفين عن الضيوف فأنشئ الشبكتين على الراوتر.
- **منع الإنترنت عن شبكة.** ضع الكاميرات في شبكة خاصة بها، وقاعدة واحدة في الراوتر تمنع عنها الإنترنت.
- **إتاحة العثور على الطابعات والشاشات** من شبكة أخرى. هذا إعداد في الراوتر يسمى غالبًا mDNS أو Bonjour.
- **قياس السرعة والبيانات.** دقة الحدود والأرقام هي دقة تقارير الراوتر نفسها.

**ما الذي لا يستطيع فعله**

- **حجب المواقع أو تصفية المحتوى.** كثيرًا ما يُلزم القانون المدارس بذلك. تقوم بهذه المهمة خدمة تصفية DNS أو جدار ناري مزود بمرشح للمواقع أو مرشح داخل الراوتر. اضبطه لشبكة الطلاب. والدخول الشخصي هنا يساعد: ترى من استخدم الشبكة ومتى، لا الصفحات التي زارها.
- **إرسال فواتير شهرية أو التذكير بالدفع أو إدارة الموزعين.** برنامج الفوترة أفضل لهذه المهمة. سيتيح تحديث لاحق لهذا البرنامج إنشاء العملاء وتمديدهم وإيقافهم هنا تلقائيًا. وحتى ذلك الحين يمكنه إعطاؤك ملفًا لصفحة «استيراد المستخدمين».
- **فحص الأجهزة من الفيروسات أو التحديثات الناقصة.** استخدم مضاد الفيروسات أو برنامج إدارة الأجهزة.
- **ضبط نقاط الوصول أو تغيير قنواتها.** استخدم تطبيق الشركة المصنّعة.
- **التعرّف على كل هاتف مجددًا.** تغيّر الهواتف عنوانها عمدًا. اطلب إيقاف «العنوان الخاص» لشبكتك إذا كان التعرّف على الجهاز ضروريًا.

**معلومات مفيدة**

- **يسري التغيير بدءًا من الدخول التالي.** من هو متصل الآن يحتفظ بالسرعة القديمة حتى ذلك الحين.
- **حواسيب الشركة العاملة بنظام Windows 11** يُفضّل أن تدخل بشهادة. وتحتاج حسابات Google Workspace إلى طريقة دخول أخرى. سيأتي كلاهما مع تحديث لاحق.
- **إذا كان هذا الخادم متوقفًا،** فالراوتر هو الذي يقرر مصير عمليات الدخول الجديدة. راجع «إذا تعذّر الوصول إلى هذا الخادم» في صفحة كل راوتر.
