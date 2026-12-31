import React, {type ReactNode} from 'react';

export type EventItem = {
  title: string;
  date: string;
  link: string;
  image: string;
  // 以下は、イベントが1件のときの大きなカードで表示する（省略可）
  time?: string;
  venue?: string;
};

// トップページに載せる開催予定のイベント（過去のイベントは connpass の一覧から見てもらう）
const Events: EventItem[] = [
  {
    title: 'Japan FinOps Meetup#7',
    date: "次回: 2027年1月27日(水)",
    time: '18:00〜21:00',
    venue: '麻布台ヒルズ 森JPタワー 36階',
    link: 'https://finops.connpass.com/event/415199/',
    image: 'https://media.connpass.com/thumbs/e0/bc/e0bc8909036a146c8a910cc03315d75c.png',
  },
];

export default Events;
