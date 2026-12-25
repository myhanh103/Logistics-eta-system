import { useQuery } from "@tanstack/react-query";
import { Fragment, useRef, useState } from "react";
import {
  ArrowRight,
  CalendarDays,
  ChevronDown,
  CircleUserRound,
  MapPin,
  Package,
  Route,
  Search,
  ShieldCheck,
  Truck,
  UserRound,
} from "lucide-react";

import map from "@/features/landing/assets/bando.webp";
import bridge from "@/features/landing/assets/cau.webp";
import etaMap from "@/features/landing/assets/eta.webp";
import office from "@/features/landing/assets/phong.webp";
import dashboard from "@/features/landing/assets/quan-ly.webp";
import { extApiRequest } from "@/shared/api";
import { landingContent } from "./landingContent";
import "./LandingPage.css";

const TAB_ICONS = { eta: MapPin, schedule: CalendarDays, fleet: Truck, order: Package };
const ROLE_ICONS = [UserRound, Truck, Route, ShieldCheck];
const ABILITY_IMAGES = { eta: etaMap, orders: dashboard, dispatch: office, route: map };
const FIRST_RIGHT_NAV = "vai-tro";
const SOCIAL_ICONS = {
  instagram: [
    "Instagram",
    "M7 2h10a5 5 0 0 1 5 5v10a5 5 0 0 1-5 5H7a5 5 0 0 1-5-5V7a5 5 0 0 1 5-5zm5 6a4 4 0 1 0 0 8 4 4 0 0 0 0-8zm5.5-1.5h.01",
  ],
  facebook: ["Facebook", "M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"],
  tiktok: [
    "TikTok",
    "M21 7.917v4.034a9.948 9.948 0 0 1-5-1.951v4.5a6.5 6.5 0 1 1-8-6.326v4.326a2.5 2.5 0 1 0 4 2V3h4.083A6.005 6.005 0 0 0 21 7.917z",
  ],
};

const Mark = () => (
  <svg
    viewBox="0 0 32 28"
    width="30"
    height="26"
    fill="none"
    strokeWidth="2.6"
    strokeLinecap="round"
    aria-hidden="true"
  >
    <path d="M14 3l11 11-11 11" stroke="#2f7fa3" strokeLinejoin="round" />
    <path d="M3 9.5h13M1 14h22M3 18.5h13" stroke="#176a78" />
  </svg>
);

const Head = ({ title, children }) => (
  <div className="lp-head">
    <h2>{title}</h2>
    {children && <p>{children}</p>}
  </div>
);

export default function LandingPage({ onOpen }) {
  const { data: info } = useQuery({
    queryKey: ["public-info"],
    queryFn: () => extApiRequest("/public/info"),
    refetchInterval: 30000,
  });
  const t = landingContent(info?.stats);
  const number = (key) => {
    const value = info?.stats?.[key];
    if (value == null) return "–";
    return value.toLocaleString("vi-VN") + (key.endsWith("_min") ? ` ${t.minutes}` : "");
  };
  const [tabId, setTabId] = useState("eta");
  const [, field, example, hint] = t.tabs[tabId];
  const findInput = useRef(null);
  const dialog = useRef(null);
  const [policy, setPolicy] = useState(0);

  return (
    <div className="landing" id="dau-trang">
      <header className="lp-bar">
        <div className="lp-wrap lp-bar-top">
          <a href="#dau-trang" className="lp-brand">
            <Mark />
            <span>
              SMART LOGISTICS
              <small>{t.brandSub}</small>
            </span>
          </a>
          <div className="lp-tools">
            <button type="button" onClick={() => findInput.current.focus()}>
              <Search size={20} aria-hidden="true" /> <span>{t.track}</span>
            </button>
            <button type="button" onClick={() => onOpen("login")}>
              <CircleUserRound size={20} aria-hidden="true" /> {t.signIn}
            </button>
          </div>
        </div>
        <nav className="lp-wrap" aria-label={t.navLabel}>
          {Object.entries(t.nav).map(([id, label]) => (
            <a key={id} href={`#${id}`} className={id === FIRST_RIGHT_NAV ? "lp-nav-right" : undefined}>
              {label}
            </a>
          ))}
        </nav>
      </header>

      <main>
        <section className="lp-hero">
          <img src={bridge} alt={t.heroAlt} fetchPriority="high" />
          <div className="lp-wrap">
            <h1>
              {t.heroTitle[0]}
              <br />
              {t.heroTitle[1]}
            </h1>
            <form
              className="lp-find"
              onSubmit={(e) => {
                e.preventDefault();
                onOpen(tabId === "order" ? "register" : "login");
              }}
            >
              <div className="lp-tabs" role="group" aria-label={t.tabsLabel}>
                {Object.entries(TAB_ICONS).map(([id, Icon]) => (
                  <button key={id} type="button" aria-pressed={id === tabId} onClick={() => setTabId(id)}>
                    <Icon size={20} aria-hidden="true" />
                    {t.tabs[id][0]}
                  </button>
                ))}
              </div>
              <label htmlFor="lp-find">{field}</label>
              <input id="lp-find" ref={findInput} placeholder={example} autoComplete="off" />
              <p>{hint}</p>
              <button type="submit" className="lp-btn">
                {tabId === "order" ? t.order : t.track}
              </button>
            </form>
          </div>
        </section>

        <div className="lp-wrap lp-body">
          <section id="gioi-thieu">
            <Head title={t.aboutTitle}>{t.aboutText}</Head>
            <div className="lp-grid lp-2">
              {t.about.map((c) => (
                <article key={c.title} className="lp-card">
                  <h3>{c.title}</h3>
                  <p>{c.text}</p>
                  <span className="lp-pill">{c.pill}</span>
                  <ul className="lp-tags">
                    {c.tags.map((t) => (
                      <li key={t}>{t}</li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>
          </section>

          <section id="giai-phap">
            <Head title={t.problemsTitle}>{t.problemsText}</Head>
            <div className="lp-grid lp-4">
              {t.problems.map(([q, a, tag]) => (
                <article key={q} className="lp-card">
                  <h3>{q}</h3>
                  <p>{a}</p>
                  <span className="lp-pill">{tag}</span>
                </article>
              ))}
            </div>
          </section>

          <section className="lp-stats" aria-label={t.statsTitle}>
            <p>{t.statsTitle}</p>
            <dl>
              {Object.entries(t.stats).map(([key, label]) => (
                <div key={key}>
                  <dt>{label}</dt>
                  <dd>{number(key)}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section id="nang-luc">
            <Head title={t.abilitiesTitle} />
            <div className="lp-grid lp-5">
              {Object.entries(t.abilities).map(([key, [title, text]]) => (
                <article key={key} className="lp-card lp-ability">
                  <div className={key === "orders" ? "lp-shot" : undefined}>
                    {ABILITY_IMAGES[key] ? (
                      <img src={ABILITY_IMAGES[key]} alt="" width="424" height="216" loading="lazy" />
                    ) : (
                      <span className="lp-link-art" aria-hidden="true">
                        <Package size={24} />
                        <i />
                        <MapPin size={24} />
                        <i />
                        <UserRound size={24} />
                      </span>
                    )}
                    {key === "eta" && (
                      <ol className="lp-eta-list" aria-hidden="true">
                        {[1, 2, 3].map((n) => (
                          <li key={n}>
                            {t.stop} {n}
                          </li>
                        ))}
                      </ol>
                    )}
                  </div>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </article>
              ))}
            </div>
          </section>

          <section id="quy-trinh" className="lp-process">
            <Head title={t.stepsTitle}>{t.stepsText}</Head>
            <ol className="lp-card">
              {t.steps.map(([name, text], i) => (
                <Fragment key={name}>
                  {i > 0 && (
                    <li className="lp-arrow" aria-hidden="true">
                      <ArrowRight size={18} />
                    </li>
                  )}
                  <li>
                    <span aria-hidden="true">0{i + 1}</span>
                    <p>
                      <b>{name}</b>
                      {text}
                    </p>
                  </li>
                </Fragment>
              ))}
            </ol>
          </section>

          <section id="khac-biet" className="lp-why">
            <div>
              <span className="lp-pill lp-pill-dark">{t.whyTag}</span>
              <h2>{t.whyTitle}</h2>
            </div>
            <ul>
              {t.reasons.map(([title, text]) => (
                <li key={title}>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </li>
              ))}
            </ul>
          </section>

          <section id="vai-tro" className="lp-split">
            <Head title={t.rolesTitle}>{t.rolesText}</Head>
            <div>
              <ul className="lp-roles">
                {ROLE_ICONS.map((Icon, i) => (
                  <li key={t.roles[i]}>
                    <Icon size={20} aria-hidden="true" /> {t.roles[i]}
                  </li>
                ))}
              </ul>
              <div className="lp-grid lp-3">
                {t.roleCards.map(([text, who, job]) => (
                  <article key={who} className="lp-card lp-role">
                    <p>{text}</p>
                    <h3>{who}</h3>
                    <small>{job}</small>
                  </article>
                ))}
              </div>
            </div>
          </section>

          <section id="hoi-dap" className="lp-split">
            <Head title={t.faqTitle}>{t.faqText}</Head>
            <div className="lp-faq">
              {t.faqs.map(([q, short, a]) => (
                <details key={q}>
                  <summary>
                    <b>{q}</b>
                    <span>{short}</span>
                    <ChevronDown size={17} aria-hidden="true" />
                  </summary>
                  <p>{a}</p>
                </details>
              ))}
            </div>
          </section>
        </div>
      </main>

      <footer id="lien-he" className="lp-foot" lang="en">
        <div className="lp-wrap lp-foot-cols">
          <div>
            <h2>{t.footer.contactTitle}</h2>
            <p>SMART LOGISTICS &amp; ETA</p>
            {Object.entries(t.footer.contact).map(([key, label]) => (
              <p key={key}>
                {label}: {info?.contact[key] || <i>{t.footer.pending}</i>}
              </p>
            ))}
            <h2>{t.footer.followTitle}</h2>
            <div className="lp-social">
              {Object.entries(SOCIAL_ICONS).map(([key, [name, path]]) => {
                const url = info?.social[key];
                const icon = (
                  <svg
                    viewBox="0 0 24 24"
                    width="22"
                    height="22"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d={path} />
                  </svg>
                );
                return url ? (
                  <a key={key} href={url} target="_blank" rel="noreferrer" aria-label={name}>
                    {icon}
                  </a>
                ) : (
                  <span
                    key={key}
                    role="img"
                    aria-label={`${name}: ${t.footer.noLink}`}
                    title={`${name}: ${t.footer.noLink}`}
                  >
                    {icon}
                  </span>
                );
              })}
            </div>
          </div>
          <div>
            <h2>{t.footer.policyTitle}</h2>
            {t.footer.policies.map((name, i) => (
              <button
                key={name}
                type="button"
                onClick={() => {
                  setPolicy(i);
                  dialog.current.showModal();
                }}
              >
                {name}
              </button>
            ))}
          </div>
        </div>
        <p className="lp-wrap lp-copy">© 2026 SMART LOGISTICS &amp; ETA. {t.footer.copy}</p>
      </footer>

      <dialog ref={dialog} className="lp-dialog" aria-labelledby="lp-policy">
        <h2 id="lp-policy">{t.policies[policy][0]}</h2>
        <p>{t.policies[policy][1]}</p>
        <small>{t.policyNote}</small>
        <form method="dialog">
          <button className="lp-btn">{t.close}</button>
        </form>
      </dialog>
    </div>
  );
}
