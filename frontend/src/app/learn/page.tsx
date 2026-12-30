import type { Metadata } from "next";
import Link from "next/link";
import { Card, PageTitle } from "@/components/ui";

export const metadata: Metadata = { title: "Yangi boshlovchilar uchun" };

const TERMS: [string, string][] = [
  ["Aksiya", "Kompaniyaning bir ulushi. Aksiya egasi kompaniya foydasidan (dividend) va narx o'sishidan daromad olishi mumkin, lekin narx tushsa zarar ko'radi."],
  ["Oddiy va imtiyozli aksiya", "Oddiy aksiya ovoz berish huquqini beradi. Imtiyozli aksiya odatda ovozsiz, lekin dividend olishda ustunlikka ega."],
  ["Ticker", "Birjadagi qisqa belgi, masalan HMKB — Hamkorbank."],
  ["ISIN", "Qimmatli qog'ozning xalqaro 12 belgili identifikatori (UZ bilan boshlanadi)."],
  ["Likvidlik", "Aksiyani tez va narxni ko'p o'zgartirmasdan sotish yoki sotib olish imkoniyati. O'zbekiston bozorida ko'p aksiyalar kunlab savdo qilinmaydi — bu muhim xavf."],
  ["Volatillik", "Narx qanchalik keskin tebranishi. Yillik 40% volatillik — narx bir yilda taxminan ±40% atrofida o'zgarishi odatiy degani."],
  ["Maksimal tushish (drawdown)", "Narx eng yuqori nuqtadan eng past nuqtagacha qancha tushgani. Eng yomon holatda qancha yo'qotish mumkinligini ko'rsatadi."],
  ["SMA (oddiy o'rtacha)", "Oxirgi N savdo kunidagi o'rtacha narx. Narx SMA dan yuqori bo'lsa, oxirgi paytda o'sish trendi bo'lgan."],
  ["RSI", "0–100 oralig'idagi ko'rsatkich. 70 dan yuqori — narx qisqa vaqtda tez o'sgan, 30 dan past — tez tushgan. Bu signal emas."],
  ["Dividend", "Kompaniya foydasining aksiyadorlarga to'lanadigan qismi."],
  ["Dividend daromadliligi", "Yillik dividend / aksiya narxi. Bank omonati foizi bilan solishtirish foydali."],
  ["Kapitalizatsiya", "Kompaniyaning bozordagi umumiy qiymati: jami aksiyalar soni × aksiya narxi."],
  ["P/E", "Kapitalizatsiya / yillik sof foyda. Masalan P/E = 8: foyda o'zgarmasa, kompaniya 8 yillik foydasi qadar baholangan. Past P/E arzonlik belgisi bo'lishi mumkin, lekin foyda tushayotgani sababli ham past bo'lishi mumkin. Zarar ko'rgan kompaniyada hisoblanmaydi."],
  ["P/B", "Kapitalizatsiya / buxgalteriya kapitali. 1 dan past — bozor kompaniyani balansidagi sof aktivlaridan arzon baholayapti (ba'zan sababi bor: aktivlar sifati past bo'lishi mumkin)."],
  ["ROE", "Sof foyda / o'z kapitali. Kompaniya aksiyadorlar pulidan qanchalik samarali foyda qilishini ko'rsatadi. Masalan 20% — har 100 so'm kapitalga yiliga 20 so'm foyda."],
  ["Qarz / kapital", "Majburiyatlar / o'z kapitali. Yuqori bo'lsa — kompaniya qarzga ko'proq tayanadi. Banklarda bu ko'rsatkich tabiiy ravishda yuqori, chunki mijozlar omonatlari majburiyat hisoblanadi."],
  ["Markaziy bank asosiy stavkasi", "Markaziy bank belgilaydigan asosiy foiz stavkasi; bank omonatlari foizlari unga yaqin bo'ladi. Dividend daromadliligini shu bilan solishtirish foydali: omonat kafolatlangan, aksiya narxi esa tushishi mumkin."],
  ["TTM", "Trailing twelve months — oxirgi 4 chorak (12 oy) bo'yicha foyda. Yillik hisobotdan yangiroq."],
  ["Bashorat oralig'i", "Statistik model narx o'tgan yildagidek tebransa, qaysi oraliqda bo'lishi mumkinligini ko'rsatadi. Kelajakni bilmaydi; kutilmagan voqealar narxni oraliqdan tashqariga chiqarishi mumkin."],
  ["Diversifikatsiya", "Pulni bitta aksiyaga emas, bir nechta turli kompaniya va aktivlarga bo'lish. Bitta kompaniyadagi muammo butun pulga ta'sir qilmasligi uchun."],
];

const BASICS: [string, string][] = [
  ["Aksiya nima?", "Kompaniyaning kichik bir bo'lagi. Aksiya sotib olsangiz, o'sha kompaniyaning kichik egasiga aylanasiz."],
  ["Qanday daromad beradi?", "Ikki yo'l bilan: 1) aksiya narxi oshsa, uni qimmatroq sotasiz; 2) kompaniya foydasidan har yili pul (dividend) to'lashi mumkin."],
  ["Qanday zarar bo'lishi mumkin?", "Narx tushsa, aksiyani arzonroq sotishga to'g'ri keladi. Kompaniya yomon ishlasa, narx juda ko'p tushishi mumkin. Bank omonatidan farqli, hech kim pulingizni kafolatlamaydi."],
  ["Qayerdan sotib olinadi?", "Toshkent fond birjasida litsenziyali broker (investitsiya vositachisi) orqali: brokerda hisob ochasiz, pul o'tkazasiz va aksiya buyurtma qilasiz. Broker xizmat haqi oladi."],
  ["Bank omonatidan nimasi farq qiladi?", "Omonat foizi oldindan ma'lum va xavfsizroq. Aksiya ko'proq daromad berishi ham, zarar keltirishi ham mumkin. Shuning uchun aksiyani omonat bilan solishtirib ko'ring."],
];

const RULES = [
  "Faqat yo'qotsangiz ham hayotingizga ta'sir qilmaydigan pulni qo'ying.",
  "Hamma pulni bitta aksiyaga qo'ymang — bir nechta kompaniyaga bo'ling.",
  "\"Sotish: Qiyin\" deb belgilangan aksiyalardan ehtiyot bo'ling: kerak paytda sota olmasligingiz mumkin.",
  "Aksiya — uzoq muddatli narsa. Bir kunlik o'zgarishlarga qarab shoshilib sotmang va sotib olmang.",
  "\"Tez boyib ketasiz\" degan va'dalarga ishonmang. O'tmishda o'sgan aksiya kelajakda ham o'sadi degani emas.",
];

export default function LearnPage() {
  return (
    <>
      <PageTitle title="Yangi boshlovchilar uchun">Aksiyalar haqida bilishingiz kerak bo&apos;lgan asosiy narsalar — 5 daqiqada.</PageTitle>
      <div className="grid md:grid-cols-2 gap-3 mb-5">
        {BASICS.map(([q, a]) => (
          <div key={q} className="card p-4">
            <h2 className="font-semibold">{q}</h2>
            <p className="text-sm text-muted mt-1.5 leading-relaxed">{a}</p>
          </div>
        ))}
        <div className="card p-4">
          <h2 className="font-semibold">Bu saytdan qanday foydalanish</h2>
          <p className="text-sm text-muted mt-1.5 leading-relaxed">
            <Link href="/stocks" className="text-accent hover:underline">Aksiyalar</Link> sahifasida kompaniyani tanlang.
            Uning sahifasida &quot;Oddiy tilda xulosa&quot; bor: xavf darajasi, sotish osonligi va dividend bank omonati
            bilan solishtirilgan.
          </p>
        </div>
      </div>
      <Card title="5 ta oddiy qoida" className="mb-5">
        <ol className="list-decimal pl-5 space-y-1.5 text-sm leading-relaxed">
          {RULES.map((r) => <li key={r}>{r}</li>)}
        </ol>
      </Card>
      <h2 className="text-lg font-semibold mb-3">Atamalar lug&apos;ati</h2>
      <Card>
        <dl className="divide-y divide-border">
          {TERMS.map(([t, d]) => (
            <div key={t} className="py-3">
              <dt className="font-medium">{t}</dt>
              <dd className="text-sm text-muted mt-1 leading-relaxed">{d}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </>
  );
}
