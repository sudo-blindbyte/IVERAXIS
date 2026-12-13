'use client';
import { useState } from 'react';

// [name, websites, standard scans, advanced scans] from the proposed launch pricing
const PLANS = [['Free', 1, 0, 0], ['Starter', 2, 2, 0], ['Growth', 5, 10, 2], ['Business', 15, 30, 10]] as const;
const ROWS: [string, ...string[]][] = [
  ['Websites', '1', '2', '5', '15'], ['Quick checks', '3', '10', '30', '100'], ['Standard scans', 'Limited trial', '2', '10', '30'],
  ['Advanced scans', 'No', 'Add-on', '2', '10'], ['Automation', 'No', 'Weekly', 'Daily', 'Custom'], ['Team members', '1', '1', '3', '10'], ['API access', 'No', 'No', 'Limited', 'Yes'],
];
const PRICE = ['₹0', '₹499', '₹1,499', '₹3,999'];

export default function PlanFinder() {
  const [w, setW] = useState(2), [s, setS] = useState(2), [a, setA] = useState(0);
  const i = PLANS.findIndex(p => w <= p[1] && s <= p[2] && a <= p[3]);
  return (
    <>
      <div className="calc">
        <label htmlFor="w">Websites <output>{w}</output><input id="w" type="range" min={1} max={15} value={w} onChange={e => setW(+e.target.value)} /></label>
        <label htmlFor="s">Standard scans a month <output>{s}</output><input id="s" type="range" min={0} max={30} value={s} onChange={e => setS(+e.target.value)} /></label>
        <label htmlFor="a">Advanced scans a month <output>{a}</output><input id="a" type="range" min={0} max={10} value={a} onChange={e => setA(+e.target.value)} /></label>
      </div>
      <p id="fit" aria-live="polite">{i < 0 ? 'This needs an Enterprise quote.' : `${PLANS[i][0]} covers this, about ${s * 5 + a * 15} scan credits a month.`}</p>
      <div className="table">
        <table>
          <thead><tr><th>Per month</th>{PLANS.map((p, k) => <th key={p[0]} className={k === i ? 'on' : ''}>{p[0]}<b>{PRICE[k]}</b></th>)}</tr></thead>
          <tbody>{ROWS.map(([label, ...cells]) => <tr key={label}><td>{label}</td>{cells.map((c, k) => <td key={k} className={k === i ? 'on' : ''}>{c}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </>
  );
}
