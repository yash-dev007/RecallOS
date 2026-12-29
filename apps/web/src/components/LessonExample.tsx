"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, AudioLines, BookOpen, CalendarClock, Check, ChevronDown, FileText, Languages, Loader2, Mic, Play, RotateCcw, Square, X } from "lucide-react";
import { getActiveSectionIndex } from "@/lib/scroll";
import { fetchSampleSpeech, type SampleSpeech } from "@/lib/api";

const samples = [
  { code: "en", label: "English", text: "Whales breathe air through a blowhole on top of their head. Like us, they have lungs, so they need to come up for air." },
  { code: "bn", label: "বাংলা", text: "তিমিরা তাদের মাথার উপরে অবস্থিত শ্বাসছিদ্র দিয়ে বাতাস নেয়। আমাদের মতোই তাদেরও ফুসফুস আছে, তাই শ্বাস নেওয়ার জন্য তাদের পানির পৃষ্ঠে উঠতে হয়।" },
  { code: "gu", label: "ગુજરાતી", text: "વ્હેલ તેમના માથાની ટોચ પર આવેલા છિદ્ર દ્વારા શ્વાસ લે છે. આપણી જેમ તેમને પણ ફેફસાં હોય છે, તેથી શ્વાસ લેવા માટે તેમને પાણીની સપાટી પર આવવું પડે છે." },
  { code: "hi", label: "हिन्दी", text: "व्हेल अपने सिर के ऊपर बने छेद से साँस लेती हैं। हमारी तरह उनके भी फेफड़े होते हैं, इसलिए उन्हें साँस लेने के लिए पानी की सतह पर आना पड़ता है।" },
  { code: "kn", label: "ಕನ್ನಡ", text: "ತಿಮಿಂಗಿಲಗಳು ತಮ್ಮ ತಲೆಯ ಮೇಲಿರುವ ಗಾಳಿ ಬಾಯಿಯ ಮೂಲಕ ಗಾಳಿಯನ್ನು ಉಸಿರಾಡುತ್ತವೆ. ನಮ್ಮಂತೆಯೇ ಅವುಗಳಿಗೂ ಶ್ವಾಸಕೋಶಗಳಿವೆ, ಆದ್ದರಿಂದ ಉಸಿರಾಡಲು ಅವು ನೀರಿನ ಮೇಲ್ಮೈಗೆ ಬರಬೇಕಾಗುತ್ತದೆ." },
  { code: "ml", label: "മലയാളം", text: "തിമിംഗലങ്ങൾ തലയുടെ മുകളിലുള്ള ശ്വസനദ്വാരത്തിലൂടെ വായു ശ്വസിക്കുന്നു. നമ്മളെപ്പോലെ അവയ്ക്കും ശ്വാസകോശങ്ങളുണ്ട്, അതിനാൽ ശ്വസിക്കാൻ അവ വെള്ളത്തിന്റെ ഉപരിതലത്തിലേക്ക് വരേണ്ടതുണ്ട്." },
  { code: "mr", label: "मराठी", text: "व्हेल डोक्याच्या वरच्या बाजूला असलेल्या छिद्रातून श्वास घेतात. आपल्यासारखीच त्यांनाही फुफ्फुसे असतात, त्यामुळे श्वास घेण्यासाठी त्यांना पाण्याच्या पृष्ठभागावर यावे लागते." },
  { code: "od", label: "ଓଡ଼ିଆ", text: "ତିମିଙ୍ଗଳମାନେ ସେମାନଙ୍କ ମୁଣ୍ଡର ଉପରେ ଥିବା ଶ୍ୱାସ ଛିଦ୍ର ଦ୍ୱାରା ବାୟୁ ଶ୍ୱାସ ନିଅନ୍ତି। ଆମ ଭଳି ସେମାନଙ୍କର ମଧ୍ୟ ଫୁସଫୁସ ଅଛି, ତେଣୁ ଶ୍ୱାସ ନେବାକୁ ସେମାନଙ୍କୁ ପାଣିର ପୃଷ୍ଠକୁ ଆସିବାକୁ ପଡ଼େ।" },
  { code: "pa", label: "ਪੰਜਾਬੀ", text: "ਵ੍ਹੇਲਾਂ ਆਪਣੇ ਸਿਰ ਦੇ ਉੱਪਰਲੇ ਛੇਕ ਰਾਹੀਂ ਸਾਹ ਲੈਂਦੀਆਂ ਹਨ। ਸਾਡੇ ਵਾਂਗ ਹੀ ਉਨ੍ਹਾਂ ਦੇ ਫੇਫੜੇ ਹੁੰਦੇ ਹਨ, ਇਸ ਲਈ ਸਾਹ ਲੈਣ ਲਈ ਉਨ੍ਹਾਂ ਨੂੰ ਪਾਣੀ ਦੀ ਸਤ੍ਹਾ ’ਤੇ ਆਉਣਾ ਪੈਂਦਾ ਹੈ।" },
  { code: "ta", label: "தமிழ்", text: "திமிங்கலங்கள் தங்கள் தலையின் மேல் உள்ள சுவாசத் துளை வழியாக காற்றை சுவாசிக்கின்றன. நம்மைப் போலவே அவற்றுக்கும் நுரையீரல்கள் உள்ளன, எனவே சுவாசிக்க அவை நீரின் மேற்பரப்புக்கு வர வேண்டும்." },
  { code: "te", label: "తెలుగు", text: "తిమింగలాలు వాటి తల పైభాగంలో ఉన్న శ్వాస రంధ్రం ద్వారా గాలిని పీల్చుకుంటాయి. మనలాగే వాటికీ ఊపిరితిత్తులు ఉన్నాయి, కాబట్టి శ్వాస తీసుకోవడానికి అవి నీటి ఉపరితలంపైకి రావాల్సి ఉంటుంది." },
];

const steps = [
  {
    id: "library", label: "Import", view: "Library", icon: FileText, title: "Start with your own material",
    detail: "Upload a text-based PDF or paste your notes into the Library. Open a chapter in the reader and select a sentence you want to understand.",
  },
  {
    id: "example", label: "Learn", view: "Reading tutor", icon: Languages, title: "Make sense of a passage",
    detail: "Ask the reading tutor to simplify the highlighted text, translate it or give an example. Keep the original in view and listen or read in English or any of 10 Indian languages.",
  },
  {
    id: "recall", label: "Recall", view: "Brain Test", icon: Mic, title: "Answer from memory",
    detail: "Start a Brain Test based on what you read. Speak your answer or type it, then check your transcript before submitting. Try a shorter version here by choosing an answer.",
  },
  {
    id: "review", label: "Review", view: "Daily Revision", icon: CalendarClock, title: "Know what to revisit",
    detail: "See which ideas you covered and what you missed. Daily Revision uses your answers to bring tricky concepts back sooner and space out the ones you know.",
  },
];

const choices = ["To filter oxygen through gills", "To fill their lungs with air", "To drink seawater"];

const WAVEFORM_BARS = Array.from({ length: 50 }, (_, i) => {
  const h = 2 + Math.round(Math.abs(Math.sin(i * 0.28) * Math.cos(i * 1.9)) * 16);
  return {
    d: `M${2 + i * 4} ${20 - h}v${2 * h}`,
    delay: `${-i * 65}ms`,
  };
});

function LanguageSelect({
  label,
  value,
  onSelect,
}: {
  label: string;
  value: string;
  onSelect: (index: number) => void;
}) {
  return (
    <label className="language">
      <Languages size={17} aria-hidden />
      <select aria-label={label} value={value} onChange={e => onSelect(e.target.selectedIndex)}>
        {samples.map(item => <option lang={item.code} key={item.code} value={item.code}>{item.label}</option>)}
      </select>
      <ChevronDown size={14} aria-hidden />
    </label>
  );
}
function Narration({ sample }: { sample: typeof samples[number] }) {
  const language = `${sample.code}-IN`;
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const utteranceRef = useRef<SpeechSynthesisUtterance | null>(null);
  const speechRef = useRef<Promise<SampleSpeech> | null>(null);
  const requestRef = useRef(0);
  const [playing, setPlaying] = useState(false);
  const [loading, setLoading] = useState(false);
  const [unavailable, setUnavailable] = useState(false);

  function releaseAudio() {
    if (audioRef.current) {
      audioRef.current.onended = audioRef.current.onerror = null;
      audioRef.current.pause();
      audioRef.current = null;
    }
    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current);
      audioUrlRef.current = null;
    }
    if (utteranceRef.current) {
      utteranceRef.current = null;
      window.speechSynthesis?.cancel();
    }
  }

  function stop() {
    releaseAudio();
    setPlaying(false);
  }

  // Prefetch so the first click can call audio.play() inside the user gesture.
  useEffect(() => {
    const request = fetchSampleSpeech(language);
    speechRef.current = request;
    request.catch(() => {
      if (speechRef.current === request) speechRef.current = null;
    });
    return () => {
      requestRef.current++;
      speechRef.current = null;
      releaseAudio();
      request
        .then(speech => {
          if (speech.audioUrl) URL.revokeObjectURL(speech.audioUrl);
        })
        .catch(() => {});
    };
    // releaseAudio only touches refs and the DOM.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [language]);

  useEffect(() => {
    if (!playing && !unavailable) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        requestRef.current++;
        stop();
        setUnavailable(false);
      }
    }
    function onPointerDown(e: PointerEvent) {
      const target = e.target as Element | null;
      if (!target?.closest(".player")) {
        requestRef.current++;
        stop();
        setUnavailable(false);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [playing, unavailable]);

  async function toggle() {
    if (loading) return;
    if (playing || unavailable) {
      requestRef.current++;
      stop();
      setUnavailable(false);
      return;
    }
    const id = ++requestRef.current;
    setLoading(true);
    try {
      const speech = await (speechRef.current ?? fetchSampleSpeech(language));
      if (requestRef.current !== id) {
        if (speech.audioUrl) URL.revokeObjectURL(speech.audioUrl);
        return;
      }
      speechRef.current = null;
      if (speech.mode === "browser_tts_fallback" || !speech.audioUrl) {
        const synth = window.speechSynthesis;
        if (!synth) {
          setUnavailable(true);
          return;
        }
        const line = new SpeechSynthesisUtterance(speech.text || sample.text);
        utteranceRef.current = line;
        line.lang = language;
        const voice = synth.getVoices().find(v => v.lang.split(/[-_]/)[0] === sample.code);
        if (voice) line.voice = voice;
        line.onend = line.onerror = (event: SpeechSynthesisEvent) => {
          if (utteranceRef.current !== line) return;
          utteranceRef.current = null;
          setPlaying(false);
          setUnavailable(event.type === "error");
        };
        setPlaying(true);
        synth.speak(line);
        return;
      }
      const audio = new Audio(speech.audioUrl);
      audioRef.current = audio;
      audioUrlRef.current = speech.audioUrl;
      audio.onended = () => {
        if (audioRef.current !== audio) return;
        stop();
      };
      audio.onerror = () => {
        if (audioRef.current !== audio) return;
        stop();
        setUnavailable(true);
      };
      setPlaying(true);
      await audio.play();
    } catch {
      if (requestRef.current === id) {
        speechRef.current = null;
        setPlaying(false);
        setUnavailable(true);
      }
    } finally {
      if (requestRef.current === id) setLoading(false);
    }
  }

  return (
    <>
      <button type="button" className="listen" onClick={toggle} disabled={loading} aria-busy={loading} aria-label={unavailable ? "Close transcript" : playing ? "Stop narration" : "Play sample lesson"}>
        {unavailable
          ? <X size={18} />
          : loading
            ? <Loader2 size={18} className="animate-spin" aria-hidden />
            : playing
              ? <Square size={15} fill="currentColor" />
              : <Play size={17} fill="currentColor" />}
      </button>
      <div className="sample-track">
        <span>How whales breathe</span>
        <svg className="waveform" data-playing={playing} viewBox="0 0 200 40" preserveAspectRatio="none" aria-hidden>
          {WAVEFORM_BARS.map((bar, i) => (
            <path key={i} d={bar.d} style={{ animationDelay: bar.delay }} />
          ))}
        </svg>
      </div>
      <div role="status" className="transcript">
        {unavailable && <small>Voice unavailable on this device. Read along below.</small>}
        {(playing || unavailable) && <p lang={sample.code}>{sample.text}</p>}
      </div>
    </>
  );
}

export function LessonExample({ signedIn }: { signedIn: boolean }) {
  const [sample, setSample] = useState(samples[0]);
  const [step, setStep] = useState(0);
  const [answer, setAnswer] = useState<number>();
  const tour = useRef<HTMLElement>(null);

  function goToScene(id: string) {
    const scene = document.getElementById(id);
    if (!scene) return;
    scene.focus({ preventScroll: true });
    scene.scrollIntoView({
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
      block: "start",
    });
  }

  useEffect(() => {
    const scenes = Array.from(tour.current!.querySelectorAll<HTMLElement>(".scene"));
    const header = document.querySelector(".landing-header");
    let rafId = 0;

    function updateStep() {
      rafId = 0;
      const headerBottom = header ? header.getBoundingClientRect().bottom : 0;
      const center = (window.innerHeight + headerBottom) / 2;
      const active = getActiveSectionIndex(
        scenes.map(scene => scene.getBoundingClientRect().top),
        center
      );
      setStep(prev => (prev === active ? prev : active));
    }

    function scheduleUpdate() {
      if (!rafId) rafId = requestAnimationFrame(updateStep);
    }

    updateStep();
    window.addEventListener("scroll", scheduleUpdate, { passive: true });
    window.addEventListener("resize", scheduleUpdate, { passive: true });
    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("scroll", scheduleUpdate);
      window.removeEventListener("resize", scheduleUpdate);
    };
  }, []);

  return (
    <>
      <section aria-label="Introduction" className="hero mx-auto grid landing-frame items-center px-5">
        <div className="text-center md:text-left">
          <p className="eyebrow justify-center md:justify-start"><AudioLines size={21} aria-hidden /> Voice lessons with Sarvam AI</p>
          <h1>Read it.<br /><em>Say it back.</em></h1>
          <p className="mx-auto max-w-[480px] text-pretty leading-relaxed text-charcoal/80 md:mx-0 lg:text-lg xl:text-[19px]">
            Turn your PDFs and notes into questions. Answer out loud in English or any of 10 Indian languages and see what to review while the chapter is still fresh.
          </p>
          <div className="mt-6 flex flex-wrap items-center justify-center gap-2 min-[371px]:gap-4 md:justify-start lg:mt-8 lg:gap-7">
            <Link href={signedIn ? "/dashboard" : "/register"} className="cta">{signedIn ? "Open dashboard" : "Start learning"} <ArrowRight size={18} aria-hidden /></Link>
            <a href="#example" className="try-lesson inline-flex items-center gap-2 font-medium">
              <BookOpen size={19} aria-hidden /> Try a lesson
            </a>
          </div>
        </div>
        <figure>
          <Image src="/whale.webp" alt="A humpback whale leaps from the waves on the pages of an open book" width={1402} height={1122} priority unoptimized />
          <figcaption className="player">
            <Narration key={sample.code} sample={sample} />
            <LanguageSelect label="Sample audio language" value={sample.code} onSelect={i => setSample(samples[i])} />
          </figcaption>
        </figure>
      </section>
      <section id="how" tabIndex={-1} className="walkthrough" ref={tour} aria-labelledby="tour-title">
        <div className="tour-layout landing-frame mx-auto px-5">
          <div className="guide">
            <h2 id="tour-title">From page to <em>memory.</em></h2>
            <nav aria-label="Lesson steps">
              {steps.map(({ id, label, title, detail }, i) => (
                <a key={id} href={`#${id}`} aria-current={step === i ? "step" : undefined}>
                  <span className="number">0{i + 1}</span>
                  <span className="short-label">{label}</span>
                  <span className="long-label">{title}</span>
                  {step === i && <span className="step-detail">{detail}</span>}
                </a>
              ))}
            </nav>
          </div>
          <div className="scenes">
            {steps.map(({ id, icon: Icon, title, detail, view }, i) => (
              <article key={id} id={id} className="scene" data-current={step === i} tabIndex={-1}>
                <div className="scene-intro">
                  <h3>{title}</h3>
                  <p className="step-detail">{detail}</p>
                </div>
                <div className="sheet">
                  <div className="sheet-bar">
                    <Icon size={19} aria-hidden />
                    {view}
                    <span>Sample lesson</span>
                  </div>
                  {id === "library" && <>
                    <div className="source">
                      <div className="cover">
                        Marine Biology
                        <Image src="/whale.webp" alt="" width={160} height={128} unoptimized />
                      </div>
                      <div>
                        <p className="text-sm text-charcoal/70">Marine Biology.pdf</p>
                        <h3>How whales breathe</h3>
                        <p className="text-sm text-charcoal/70">Chapter 2 · Page 14</p>
                      </div>
                    </div>
                    <blockquote>Whales spend their lives in water. <mark>Unlike fish, whales must surface periodically for pulmonary respiration.</mark></blockquote>
                    <a className="next" href="#example">Explain the highlight <ArrowRight size={17} /></a>
                  </>}
                  {id === "example" && <>
                    <blockquote>“Unlike fish, whales must surface periodically for pulmonary respiration.”</blockquote>
                    <div className="explanation">
                      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-sm font-semibold text-forest">
                        In simpler words <LanguageSelect label="Explanation language" value={sample.code} onSelect={i => setSample(samples[i])} />
                      </div>
                      <p lang={sample.code} aria-live="polite">{sample.text}</p>
                    </div>
                    <a className="next" href="#recall">Test my recall <ArrowRight size={17} /></a>
                  </>}
                  {id === "recall" && <>
                    <h3>Why do whales come to the surface?</h3>
                    {choices.map((choice, index) => (
                      <button type="button" className="choice" key={choice} aria-pressed={answer === index} onClick={() => {
                        setAnswer(index);
                        goToScene("review");
                      }}>
                        <span>{answer === index ? <Check size={16} /> : "ABC"[index]}</span>{choice}
                      </button>
                    ))}
                  </>}
                  {id === "review" && <>
                    <div aria-live="polite">
                      <h3>{answer === undefined ? "What makes an answer complete?" : answer === 1 ? "Correct. You remembered why." : "Not quite. Let’s revisit breathing."}</h3>
                      {answer !== undefined && <p className="mb-3">You chose “{choices[answer]}”.</p>}
                      <p>Whales have lungs. They breathe air through a blowhole at the surface. Fish use gills to get oxygen from water.</p>
                      <div className="revision">
                        <CalendarClock size={22} aria-hidden />
                        <div><strong>{answer === undefined ? "Your next review" : answer === 1 ? "Review later" : "Review sooner"}</strong>
                          <p>{answer === undefined ? "Try the question to see how your answer changes the timing." : answer === 1 ? "You recalled the role of the lungs, so you can wait longer before practicing this idea again." : "Practice the difference between lungs and gills again while the explanation is fresh."}</p>
                        </div>
                      </div>
                    </div>
                    <button type="button" className="next" onClick={() => {
                      setAnswer(undefined);
                      goToScene(answer === undefined ? "recall" : "library");
                    }}>
                      {answer === undefined ? "Try the question" : "Restart lesson"} <RotateCcw size={16} />
                    </button>
                  </>}
                </div>
              </article>
            ))}
          </div>
        </div>
      </section>
    </>
  );
}
