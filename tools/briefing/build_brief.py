import base64, sys, os
from playwright.sync_api import sync_playwright
A = "/home/claude/work/brief/assets/"
def b64(path, mime="image/png"):
    return "data:%s;base64,%s" % (mime, base64.b64encode(open(path, "rb").read()).decode())
SLUCI = b64("/home/claude/work/sluci/static/logo-full.png")

CSS = """
@page { size: A4; margin: 0 }
*{box-sizing:border-box;margin:0;padding:0}
html{font-family:'Inter','DejaVu Sans',sans-serif;color:#10233f;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{width:210mm;height:297mm;position:relative;overflow:hidden;page-break-after:always;padding:16mm 16mm 14mm}
.page:last-child{page-break-after:auto}
h1{font-size:30pt;line-height:1.08;letter-spacing:-.02em;font-weight:800}
h2{font-size:19pt;line-height:1.15;letter-spacing:-.01em;font-weight:800;color:#0B1F3A}
h3{font-size:11pt;font-weight:700;color:#0B1F3A}
p{font-size:10.4pt;line-height:1.55;color:#26405f}
.kicker{font-size:8pt;font-weight:700;letter-spacing:.16em;text-transform:uppercase;color:#0B5CAD;margin-bottom:5pt}
.foot{position:absolute;left:16mm;right:16mm;bottom:8mm;display:flex;justify-content:space-between;font-size:7pt;color:#7a8ba3;border-top:.6pt solid #dbe3ee;padding-top:4pt}
/* cover */
.cover{background:#0B1F3A;color:#fff;padding:0}
.cover .top{padding:16mm 16mm 0;display:flex;justify-content:space-between;align-items:flex-start}
.card{background:#fff;border-radius:10pt;padding:9pt 12pt;display:flex;align-items:center;justify-content:center}
.cover h1{color:#fff;font-size:40pt;margin:0 0 10pt}
.cover h1 em{font-style:normal;color:#F2B233}
.cover .lede{color:#c9d6ea;font-size:12pt;line-height:1.5;max-width:140mm}
.cover .for{position:absolute;left:16mm;right:16mm;bottom:16mm;border-top:1pt solid #2b4670;padding-top:10pt;display:flex;justify-content:space-between;color:#c9d6ea;font-size:8.5pt}
.cover .for b{color:#fff;font-size:11pt;display:block;margin-top:2pt}
.chip{border:1pt solid #2f5da0;color:#c9d6ea;border-radius:20pt;padding:4pt 10pt;font-size:8pt;font-weight:600}
.partycard{min-width:62mm;height:30mm}
.partyword{font-weight:800;font-size:17pt;color:#0B1F3A;text-align:center;line-height:1.1}
.partyword small{display:block;font-size:6.8pt;font-weight:600;letter-spacing:.1em;color:#0B5CAD;margin-top:3pt;text-transform:uppercase}
/* story */
.three{display:grid;grid-template-columns:repeat(3,1fr);gap:8pt;margin:10pt 0 0}
.rec{background:#fff;border:1pt solid #d6e0ee;border-radius:9pt;padding:12pt}
.rec .src{font-size:7pt;letter-spacing:.12em;text-transform:uppercase;color:#0B5CAD;font-weight:700}
.rec .nm{font-size:15pt;font-weight:800;margin:4pt 0 2pt;color:#0B1F3A}
.rec .meta{font-size:8pt;color:#5b708d}
.ref{background:#0B1F3A;color:#fff;border-radius:10pt;padding:14pt 16pt;display:flex;justify-content:space-between;align-items:center;margin-top:0}
.ref code{font-family:'DejaVu Sans Mono',monospace;font-size:11.6pt;letter-spacing:.04em;color:#F2B233}
.ref span{font-size:8pt;color:#c9d6ea}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:12pt;margin-top:14pt}
.before,.after{border-radius:10pt;padding:14pt}
.before{background:#fdf1ee;border:1pt solid #f2cfc7}.after{background:#eaf6ef;border:1pt solid #c4e3d0}
.before h3{color:#9a3a22}.after h3{color:#1c6b43}
.before p,.after p{margin-top:4pt}
/* myth fact */
.mf{display:grid;grid-template-columns:1fr 1fr;gap:10pt}
.mf > div{border-radius:9pt;padding:12pt 12pt;background:#f4f7fb;border:1pt solid #e2e9f3}
.mf .q{font-size:8pt;font-weight:700;color:#9a3a22;letter-spacing:.05em;text-transform:uppercase}
.mf .a{font-size:10.8pt;font-weight:700;color:#0B1F3A;margin-top:3pt;line-height:1.35}
.mf .n{font-size:9.2pt;color:#4a6180;margin-top:4pt;line-height:1.45}
/* steps */
.steps{display:grid;grid-template-columns:repeat(5,1fr);gap:6pt;margin-top:8pt}
.step{background:#0B5CAD;color:#fff;border-radius:9pt;padding:11pt 9pt;min-height:44mm}
.step i{font-style:normal;display:inline-block;width:16pt;height:16pt;border-radius:50%;background:#fff;color:#0B5CAD;font-weight:800;text-align:center;line-height:16pt;font-size:9pt}
.step b{display:block;margin:6pt 0 4pt;font-size:10.4pt;line-height:1.2}
.step span{font-size:8.6pt;line-height:1.4;color:#dce9fb}
/* tests */
.tests{display:flex;flex-direction:column;gap:8pt;margin-top:10pt}
.t{display:grid;grid-template-columns:34pt 1fr 1fr;gap:12pt;align-items:start;border:1pt solid #d6e0ee;border-radius:9pt;padding:11pt 12pt;background:#fff}
.t .no{width:26pt;height:26pt;border-radius:50%;background:#F2B233;color:#0B1F3A;font-weight:800;text-align:center;line-height:26pt;font-size:11pt}
.t h3{font-size:11pt}.t p{font-size:9.2pt;line-height:1.45}
.t .ev{font-size:8.8pt;color:#0B5CAD;font-weight:600;line-height:1.4}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8pt;margin-top:10pt}
.stat{background:#0B1F3A;border-radius:9pt;padding:10pt;color:#fff}
.stat b{display:block;font-size:24pt;color:#F2B233;font-weight:800;letter-spacing:-.02em}
.stat span{font-size:8.4pt;line-height:1.35;color:#c9d6ea}
/* timeline */
.tl{margin-top:8pt;position:relative;padding-left:18pt}
.tl:before{content:'';position:absolute;left:5pt;top:4pt;bottom:4pt;width:2pt;background:#c9d6ea}
.tl > div{position:relative;margin-bottom:13pt}
.tl > div:before{content:'';position:absolute;left:-17pt;top:3pt;width:10pt;height:10pt;border-radius:50%;background:#0B5CAD;border:2pt solid #fff;box-shadow:0 0 0 1pt #0B5CAD}
.tl b{font-size:11pt;color:#0B1F3A}.tl p{font-size:9.8pt;margin-top:1pt}
.quote{margin-top:14pt;border-left:4pt solid #F2B233;padding:6pt 0 6pt 14pt;font-size:15pt;line-height:1.35;font-weight:700;color:#0B1F3A}
.equal{display:flex;gap:8pt;margin-top:8pt}
.equal > div{flex:1;border-radius:9pt;background:#f4f7fb;border:1pt solid #e2e9f3;padding:12pt;text-align:center;font-weight:700;font-size:11pt;color:#0B1F3A}
.equal > div.me{background:#0B5CAD;color:#fff;border-color:#0B5CAD}
.contact{margin-top:10pt;background:#0B1F3A;color:#fff;border-radius:10pt;padding:11pt 14pt;display:flex;justify-content:space-between;font-size:9pt}
.contact b{color:#F2B233}
"""

NODES = """<svg viewBox="0 0 400 220" width="100%" height="100%" style="position:absolute;right:-10mm;bottom:48mm;width:150mm;opacity:.9">
<g stroke="#2f5da0" stroke-width="1.4" fill="none">
<path d="M20 170 L110 110 L190 150 L270 70 L370 120"/><path d="M110 110 L150 40 L270 70"/><path d="M190 150 L240 200 L370 120"/><path d="M20 170 L60 205 L190 150"/></g>
<g fill="#F2B233"><circle cx="270" cy="70" r="9"/></g>
<g fill="#7fb0ee"><circle cx="20" cy="170" r="5"/><circle cx="110" cy="110" r="6"/><circle cx="190" cy="150" r="6"/><circle cx="370" cy="120" r="5"/><circle cx="150" cy="40" r="4"/><circle cx="240" cy="200" r="4"/><circle cx="60" cy="205" r="4"/></g></svg>"""

def page_foot(n, party):
    return '<div class="foot"><span>SL-UCI briefing for %s  |  AGT-SLUCI-BRF-001  |  v2.0  |  10 December 2026</span><span>%d</span></div>' % (party, n)

def html(party, somali, logo):
    pc = ('<div class="card partycard"><img src="%s" style="height:24mm"></div>' % logo) if logo else '<div class="card partycard"><div class="partyword">%s<small>%s</small></div></div>' % (party.replace(" Alliance for Equality and Development",""), somali)
    c = []
    c.append("""<section class="page cover">%s
<div class="top"><div class="card" style="height:24mm"><img src="%s" style="height:17mm"></div>%s</div>
<div style="padding:46mm 16mm 0;position:relative;z-index:2">
<div class="kicker" style="color:#F2B233">A briefing on the Somaliland Unique Client Identifier</div>
<h1>One person.<br>One reference.<br><em>Every door.</em></h1>
<p class="lede">How a random reference number can keep a mother&rsquo;s clinic card, her child&rsquo;s school place and her support payment together, without storing her name, and how anyone can check that it does what we say.</p></div>
<div style="position:absolute;left:16mm;right:16mm;bottom:40mm;display:flex;gap:6pt;flex-wrap:wrap"><span class="chip">Hodan&rsquo;s story</span><span class="chip">Myths answered</span><span class="chip">Five trust tests</span><span class="chip">The road ahead</span></div>
<div class="for"><div>Prepared for<b>%s</b></div><div style="text-align:right">AG TECH, contractor to the SL-UCI programme<b>10 December 2026</b></div></div></section>""" % (NODES, SLUCI, pc, party))

    c.append("""<section class="page" style="background:#f4f7fb"><div class="kicker">The problem in one family</div>
<h2>Meet Hodan. Three offices know her by three spellings.</h2>
<p style="margin-top:6pt">An illustration, not a real person. Hodan takes her son to a clinic in Burao, enrols him at school and collects a support payment. Each office writes her name the way it hears it.</p>
<div class="three">
<div class="rec"><div class="src">Health clinic</div><div class="nm">Xodan Cabdi</div><div class="meta">Vaccination card, born 1990</div></div>
<div class="rec"><div class="src">School</div><div class="nm">Hodan Abdi</div><div class="meta">Son&rsquo;s enrolment, born 1991</div></div>
<div class="rec"><div class="src">Support office</div><div class="nm">Hodon Cabdi</div><div class="meta">Monthly payment</div></div></div>
<div style="text-align:center;font-size:18pt;color:#0B5CAD;line-height:1;margin:5pt 0">&#8595; &#8595; &#8595;</div>
<div class="ref"><div><span>The same random reference, held by all three offices</span><br><code>SL-UCI-MDEJ-GF9R-54WK-QV7T-3QVV-0</code></div><span>demo value<br>from the prototype</span></div>
<div class="cols"><div class="before"><h3>Without a shared reference</h3><p>The clinic loses the card when the name is typed differently. The school asks her to prove who she is again. The support office pays twice, or not at all, and a clerk spends a morning sorting it out.</p></div>
<div class="after"><h3>With SL-UCI</h3><p>Each office keeps its own record and its own spelling. The reference tells them it is one person. Nobody needs her name in a central list, because the registry never holds it.</p></div></div>
<h3 style="margin-top:14pt">Why this matters to a family, a ministry and a party</h3>
<div class="mf" style="margin-top:6pt;grid-template-columns:repeat(3,1fr)">
<div><div class="a">For the family</div><div class="n">Fewer lost records, fewer repeat questions, fewer missed payments.</div></div>
<div><div class="a">For a ministry</div><div class="n">Fewer duplicate registrations and cleaner numbers for planning.</div></div>
<div><div class="a">For a party</div><div class="n">A shared system the public can trust only if every party can test it.</div></div></div>
%s</section>""" % page_foot(2, party))

    c.append("""<section class="page"><div class="kicker">The myths, answered</div>
<h2>What SL-UCI is, and what it was designed never to be</h2>
<div class="mf" style="margin-top:9pt">
<div><div class="q">Myth</div><div class="a">&ldquo;It is a new national ID card.&rdquo;</div><div class="n">It is a reference number, not a card or a credential. Nothing in it proves who you are.</div></div>
<div><div class="q">Myth</div><div class="a">&ldquo;The government will hold a list of everyone.&rdquo;</div><div class="n">The registry holds no names, addresses, birth dates, clans or biometrics. Listing links across institutions is denied to every role, administrators included.</div></div>
<div><div class="q">Myth</div><div class="a">&ldquo;It can become a voter register.&rdquo;</div><div class="n">Election use is not an approved purpose. Each purpose needs a named legal instrument, shown in a public catalogue and in the audit trail.</div></div>
<div><div class="q">Myth</div><div class="a">&ldquo;The people running it can quietly change things.&rdquo;</div><div class="n">Every action is written to a signed, hash-chained audit trail kept by a separate signer. An edit to the past shows up.</div></div>
<div><div class="q">Myth</div><div class="a">&ldquo;A computer decides who you are.&rdquo;</div><div class="n">Name matching only proposes candidates. A person reviews every one before it affects anybody.</div></div>
<div><div class="q">Myth</div><div class="a">&ldquo;One mistake follows you forever.&rdquo;</div><div class="n">A citizen can ask for a correction, a dispute or a duplicate review, and a held record keeps the service running through the local process.</div></div></div>
<h2 style="margin-top:16pt;font-size:15pt">How it works, in five steps</h2>
<div class="steps">
<div class="step"><i>1</i><b>Check locally</b><span>The institution searches its own records for a duplicate first.</span></div>
<div class="step"><i>2</i><b>Ask</b><span>It sends a scrambled token made inside the institution, never a name.</span></div>
<div class="step"><i>3</i><b>Issue</b><span>The registry returns a random reference with a check symbol.</span></div>
<div class="step"><i>4</i><b>Link</b><span>Two institutions say how they know it is one person.</span></div>
<div class="step"><i>5</i><b>Review</b><span>A person looks at every doubtful match before anything changes.</span></div></div>
<div class="quote">A reference number should be the least interesting thing about a citizen, and the most reliable.</div>
<p style="margin-top:8pt">The reference is 33 characters: 20 random characters (100 bits) and a check symbol that catches a mistyped digit. Nothing in it comes from a name, a place or a date.</p>
%s</section>""" % page_foot(3, party))

    c.append("""<section class="page" style="background:#f4f7fb"><div class="kicker">Insight</div>
<h2>Five questions that show whether any identity system deserves trust</h2>
<p style="margin-top:6pt">Use these on SL-UCI and on every proposal that follows it. The answers below come from the design and its tests, so a party adviser can run them.</p>
<div class="tests">
<div class="t"><div class="no">1</div><div><h3>Who can see it?</h3><p>Only the institution that holds a link sees that link. No role lists links across institutions.</p></div><div class="ev">Check: listing across institutions returns a denial and writes an audit entry.</div></div>
<div class="t"><div class="no">2</div><div><h3>Who can change it?</h3><p>Merging two references takes a second reviewer for higher-risk cases, and a case opener passes the case to another reviewer.</p></div><div class="ev">Check: self-approval is blocked and logged in the test suite.</div></div>
<div class="t"><div class="no">3</div><div><h3>Who watches the watcher?</h3><p>An oversight body sits outside the operating authority and outside the institutions. It decides cases about the operator&rsquo;s own conduct.</p></div><div class="ev">Check: the oversight role is read-only in the registry; decisions are in the architecture record.</div></div>
<div class="t"><div class="no">4</div><div><h3>Where does a citizen complain?</h3><p>Through the institution that holds the record, or directly to the oversight body.</p></div><div class="ev">Check: the two routes are written into the architecture record (ADR-13) and tested for separation in the prototype.</div></div>
<div class="t"><div class="no">5</div><div><h3>Can we check it ourselves?</h3><p>The code, the tests and the API contract are public. The prototype runs on a laptop with synthetic data.</p></div><div class="ev">Check: github.com/Gorse-Hill/sl-uci</div></div></div>
<div class="stats">
<div class="stat"><b>53</b><span>automated tests pass on every change</span></div>
<div class="stat"><b>15/15</b><span>duplicate-resolution scenarios run automatically</span></div>
<div class="stat"><b>0</b><span>names, dates of birth or addresses stored in the registry</span></div>
<div class="stat"><b>93%%</b><span>of true matches found in synthetic matching tests, each reviewed by a person</span></div></div>
<p style="margin-top:8pt;font-size:8pt">Matching figures come from synthetic Somali-style names across five spelling and data-quality groups. A consented pilot sample sets the final thresholds on real names.</p>
%s</section>""" % page_foot(4, party))

    c.append("""<section class="page"><div class="kicker">What happens next</div>
<h2>A short road that every party walks together</h2>
<div class="tl">
<div><b>Week 1: a 60-minute walkthrough</b><p>AG TECH shows the running prototype to party leaders and technical advisers, and answers questions live.</p></div>
<div><b>Week 2: written answers</b><p>Questions go to AG TECH in writing and the answers come back in writing. With the party&rsquo;s agreement they go to the other national parties as well.</p></div>
<div><b>Weeks 3 and 4: a look at the legal basis</b><p>A party representative joins the design review of the legal basis and the oversight arrangements, if the government convenes one.</p></div>
<div><b>Then: a pilot with consent</b><p>Two institutions test name matching on a small consented, de-identified sample, and the thresholds are set on real spellings.</p></div></div>
<h2 style="margin-top:6pt;font-size:15pt">Three things worth asking us at the walkthrough</h2>
<div class="mf" style="margin-top:8pt;grid-template-columns:repeat(3,1fr)">
<div><div class="a">What does a refused request look like?</div><div class="n">We send a request for a purpose outside the catalogue and show the refusal and its audit entry.</div></div>
<div><div class="a">What if two references are merged by mistake?</div><div class="n">A merge can be rolled back within 30 days, and the links return to where they were.</div></div>
<div><div class="a">Who decides a new purpose?</div><div class="n">A named legal instrument, listed with its dates. We show where it appears and who can read it.</div></div></div>
<h2 style="margin-top:16pt;font-size:15pt">The same briefing, the same day, for every national party</h2>
<div class="equal"><div %s>Kaah</div><div>Kulmiye</div><div>Waddani</div></div>
<p style="margin-top:8pt">Any answer given to one party is offered to the others. SL-UCI serves the public only when no party treats it as its own tool or its opponent&rsquo;s. Government keeps authority over the system. AG TECH builds and supports it as a contractor.</p>
<div class="quote">Trust in a shared system is built the way the system is: openly, with checks that outlast any one office holder.</div>
<div class="contact"><div><b>Ahmed Gorse</b><br>AG TECH, Building Intelligent Software</div><div style="text-align:right">00252637389999 (phone and WhatsApp)<br>ahmed.gorse@gmail.com</div></div>
%s</section>""" % ('class="me"' if party.startswith("Kaah") else "", page_foot(5, party)))
    return "<!doctype html><html><head><meta charset='utf-8'><style>%s</style></head><body>%s</body></html>" % (CSS, "".join(c))

def render(party, somali, logo, out):
    h = html(party, somali, logo)
    open(out.replace(".pdf", ".html"), "w").write(h)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(); pg.set_content(h); pg.wait_for_timeout(500)
        pg.pdf(path=out, format="A4", print_background=True, prefer_css_page_size=True); b.close()

if __name__ == "__main__":
    os.makedirs("out", exist_ok=True)
    render("Kaah Alliance for Equality and Development", "Isbahaysiga Sinnaanta iyo Horumarka", b64(A + "kaah_logo.png"), "out/SL-UCI_Briefing_Kaah_v2.0.pdf")
    render("Kulmiye Peace, Unity and Development Party", "Xisbiga Kulmiye", None, "out/SL-UCI_Briefing_Kulmiye_v2.0.pdf")
    render("Waddani, the Somaliland National Party", "Xisbiga Waddani", None, "out/SL-UCI_Briefing_Waddani_v2.0.pdf")
