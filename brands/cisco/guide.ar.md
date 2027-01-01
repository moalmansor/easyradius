# connect

Checked: IOS XE 17، من وثائق الشركة

لوحدة التحكم Catalyst 9800 أو سويتش Catalyst. ادخل إلى سطر الأوامر والصق الأسطر.

1. أخبر الجهاز بعنوان هذا الخادم.
   ```
   configure terminal
   aaa new-model
   radius server EASYRADIUS
    address ipv4 {server_address} auth-port 1812 acct-port 1813
    key {device_password}
    exit
   aaa group server radius EASYRADIUS-GROUP
    server name EASYRADIUS
    exit
   ```
2. استخدمه للمستخدمين مع تقرير كل بضع دقائق.
   ```
   aaa authentication dot1x EASYRADIUS group EASYRADIUS-GROUP
   aaa authorization network EASYRADIUS group EASYRADIUS-GROUP
   aaa accounting identity EASYRADIUS start-stop group EASYRADIUS-GROUP
   aaa accounting update newinfo periodic {interim_minutes}
   end
   write memory
   ```
3. في وحدة تحكم Wi-Fi افتح Configuration ← Tags & Profiles ← Policy ← سياستك ← Advanced وفعّل «Allow AAA Override».
4. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

> لا تضف هذا الخادم أبدًا إلى «aaa authentication login». فهذه القائمة تحدد من يفتح الجهاز نفسه.

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. في السويتشات، لا تضف «authentication event server dead action authorize» إلى منافذ الضيوف.
2. لأجهزة الموظفين يمكنك اختيار هذا السطر مع شبكة محدودة ليستمر عملهم.
3. للضيوف، اترك الإعداد دائمًا على «الرفض». وإلا فسيدخل أي شخص قريب بلا رمز كلما أُعيد تشغيل هذا الخادم.
4. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
