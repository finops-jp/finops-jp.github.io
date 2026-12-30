import React, {type ReactNode} from 'react';

export type EventItem = {
  title: string;
  date: string;
  link: string;
  image: string;
};

// トップページに載せる開催予定のイベント（過去のイベントは connpass の一覧から見てもらう）
const Events: EventItem[] = [
  {
    title: 'Japan FinOps Meetup#7',
    date: "次回: 2027年1月27日(水)",
    link: 'https://finops.connpass.com/event/415199/',
    image: 'https://media.connpass.com/thumbs/e0/bc/e0bc8909036a146c8a910cc03315d75c.png',
  },
];

export default Events;
