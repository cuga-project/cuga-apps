/**
 * Bharat Core Services — agents built for India. Each runs as an EXTERNAL Code
 * Engine app (`ceApp`): its own repo, image and secret, outside the all-in-one
 * (see build/external/apps/<ceApp>.conf).
 *
 * Each entry becomes a row in the "Bharat Core Services" list on the home page.
 * To add a service: add an entry here with its Code Engine app and the path it
 * is served at, and add `id → url` (and `id → app name`, if the app reports to
 * the usage collector) to _LINKS / _LINK_APPS in apps/usage_collector/main.py,
 * so the Open button is counted. No other UI change is needed.
 */
export interface BharatService {
  id: string
  /** Shown as the link text */
  name: string
  /** A few words for the hero's "New" pill, e.g. 'Indic voice agent' */
  short: string
  /** One or two plain sentences: what a user can do with it */
  description: string
  /** Short facts shown as chips */
  facts: string[]
  /** Code Engine app that serves it */
  ceApp: string
  /** Path inside that app ('/' for the app's home page) */
  path: string
  /** Where it runs on a laptop (`python main.py`) */
  localUrl: string
  /** One line under the card: how it opens (sign-in or not) */
  note: string
  /** Fixed public URL. The service lives in its own Code Engine project, so it
   *  must not be derived from wherever this gallery happens to be hosted. */
  url: string
}

/** Bharat Core — IBM's AI stack for Bharat. Wording and numbers from its site. */
export const BHARAT_CORE = {
  url: 'https://ibmbharatcore.info/',
  tagline: 'Optimized AI Stack for Bharat on IBM Sovereign Core',
  stats: [
    { value: '16+', label: 'Indic foundations' },
    { value: '11+', label: 'Indic models' },
    { value: '10+', label: 'Indic connectors' },
    { value: '5+',  label: 'Indic templates' },
  ],
}

export const BHARAT_SERVICES: BharatService[] = [
  {
    id: 'farm-assistant',
    name: 'Farm Assistant (Voice agent)',
    short: 'Indic voice agent',
    description:
      "Ask by voice or text in Hindi, Tamil, Telugu or another Indian language about FAO's guide to how women pastoralists, fishers and farmers work with land and water. Hear the answer back in the same language, with the pages it came from.",
    facts: ['Indic Voice Agent', '11 languages', 'Sarvam or open-source speech'],
    ceApp: 'bharat-core-cuga-agent-app',
    path: '/',
    localUrl: 'http://localhost:28831/',
    note: 'Opens in a new tab and asks you to sign in.',
    url: 'https://bharat-core-cuga-agent-app.1gxwxi8kos9y.us-east.codeengine.appdomain.cloud/',
  },
  {
    id: 'interact-rag',
    name: 'InterACT-RAG (Research agents)',
    short: 'Telugu research agents',
    description:
      'Ask a question in Telugu about a collection of Telugu articles. Three CUGA agents research it together: one plans, one decides each next step, one runs the searches. Watch every step live, then read the answer in Telugu or English.',
    facts: ['Indic Research Agents', '3 CUGA agents', 'Live agent trace'],
    ceApp: 'interact-rag',
    path: '/',
    localUrl: 'http://localhost:8080/',
    note: 'Opens in a new tab. No sign-in needed.',
    url: 'https://interact-rag.2co0ypehfkpn.eu-gb.codeengine.appdomain.cloud/',
  },
]
