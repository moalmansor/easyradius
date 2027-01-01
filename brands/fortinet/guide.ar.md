# connect

Checked: FortiOS 7، من وثائق الشركة

على جهاز FortiGate.

1. افتح User & Authentication ← RADIUS Servers ← Create New.
   - Name: `EasyRADIUS`
   - Authentication method: `Specify → MS-CHAP-v2`
   - IP/Name: `{server_address}`
   - Secret: `{device_password}`
2. فعّل الـ accounting من سطر الأوامر (علامة ‎>_ في الأعلى).
   ```
   config user radius
    edit "EasyRADIUS"
     set acct-interim-interval {interim_seconds}
     config accounting-server
      edit 1
       set status enable
       set server "{server_address}"
       set secret {device_password}
      next
     end
    next
   end
   ```
3. افتح User Groups ← Create New وأضف EasyRADIUS تحت «Remote Groups». لمجموعة لكل باقة اكتب اسم الباقة كاسم للمجموعة.
4. استخدم هذه المجموعة في الـ Wi-Fi أو VPN أو قاعدة الجدار الناري.
5. احفظ، ثم ارجع إلى هنا واضغط «فحص الجهاز».

# vpn

نفّذ هذا إذا كان الاتصال عبر FortiClient.

1. في إعدادات الـ VPN اختر المجموعة التي أنشأتها.
2. امنح المستخدمين حتى 30 ثانية للرد.
   ```
   config system global
    set remoteauthtimeout 30
   end
   ```

# server_down

إذا تعذّر الوصول إلى هذا الخادم فلن يستطيع أي شخص جديد الدخول. أما المتصلون الآن فيبقون عادةً متصلين حتى ينتهي وقتهم.

1. لا نعرف لدى هذه العلامة إعدادًا لهذا الأمر، فلا حاجة لتغيير شيء. سجّل هنا أنه يرفض.
2. احتفظ بحساب خاص بك داخل الراوتر لتتمكن دائمًا من فتح صفحته. لا تستخدم هذا الخادم أبدًا لمديري الراوتر نفسه.
3. جرّب مرة واحدة: أوقف هذا الخادم دقيقة، ثم حاول الاتصال بهاتف لم يكن متصلًا من قبل.
