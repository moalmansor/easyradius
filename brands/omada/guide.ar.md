# connect

Checked: وحدة تحكم Omada 5 و 6، من وثائق الشركة

في وحدة تحكم Omada، داخل موقعك.

1. افتح Settings ← Profiles ← RADIUS Profile واختر «Create New RADIUS Profile».
   - Name: `EasyRADIUS`
2. أدخل هذا الخادم.
   - Authentication Server IP: `{server_address}`
   - Authentication Port: `1812`
   - Authentication Password: `{device_password}`
3. فعّل «RADIUS Accounting» و «Interim Update».
   - Accounting Server IP: `{server_address}`
   - Accounting Port: `1813`
   - Accounting Password: `{device_password}`
   - Interim Update Interval: `{interim_seconds}`
4. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

> كل نقطة وصول تسأل بنفسها. أضف كل نقطة وصول هنا بعنوانها. وتشترك كلها في كلمة مرور واحدة لأن Omada لديه حقل واحد لها.

# guest_login

نفّذ هذا إذا كان الضيوف يدخلون عبر صفحة (يسميها Omada «Portal»).

1. افتح Settings ← Authentication ← Portal واختر «Create New Portal» لشبكة الضيوف.
2. اختر طريقة دخول الضيوف.
   - Authentication Type: `Hotspot`
   - Type: `RADIUS`
   - RADIUS Profile: `EasyRADIUS`
   - Authentication Mode: `PAP`
3. هنا تسأل وحدة التحكم نفسها. أضفها أيضًا كجهاز هنا.

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. افتح صفحة الدخول مرة أخرى وابحث عن خيارات تعذّر RADIUS في إصدارك، واتركها متوقفة.
2. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
3. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
