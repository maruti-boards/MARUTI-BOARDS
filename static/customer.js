const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const state = {
  products: [], categories: [], settings: {}, customer: null, category: "all", query: "",
  quantities: {}, cart: loadCart(), pending: new Set(), listView: false, detailId: null,
  addresses: [], selectedAddressId: "", voiceBlob: null, voiceData: "", voiceDuration: 0,
  recorder: null, recordingStream: null, recordingStarted: 0, recordingTimer: null
};
let toastTimer;
let catalogueFingerprint = "";
let revealObserver=null;

function loadCart() {
  try { return JSON.parse(localStorage.getItem("maruti-selection") || "{}"); } catch { return {}; }
}
function saveCart() {
  localStorage.setItem("maruti-selection", JSON.stringify(state.cart));
  const count = Object.values(state.cart).reduce((total, qty) => total + Number(qty || 0), 0);
  $("#cart-count").textContent = count;
}
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}
function money(value) {
  if (value === null || value === undefined || value === "") return "";
  return new Intl.NumberFormat("en-IN", {style:"currency",currency:"INR",maximumFractionDigits:2}).format(Number(value));
}
async function api(path, method="GET", data=undefined) {
  const options={method,credentials:"same-origin",headers:{}};
  if(data!==undefined){options.headers["Content-Type"]="application/json";options.body=JSON.stringify(data);}
  const response=await fetch(path,options);
  const type=response.headers.get("content-type")||"";
  const body=type.includes("application/json")?await response.json():null;
  if(!response.ok)throw new Error(body?.error||"The request could not be completed.");
  return body;
}
function notify(message) {
  const toast=$("#toast");toast.textContent=message;toast.classList.add("show");
  window.MarutiI18n?.apply();
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>toast.classList.remove("show"),3000);
}
function openOverlay(id) {
  document.getElementById(id).classList.remove("hidden");
  document.body.style.overflow="hidden";
  setTimeout(()=>document.querySelector(`#${id} input, #${id} button`)?.focus(),35);
}
function closeOverlay(id) {
  if(id==="cart-overlay"&&state.recorder?.state==="recording")stopVoiceRecording();
  document.getElementById(id)?.classList.add("hidden");
  if(!$$(".overlay:not(.hidden)").length)document.body.style.overflow="";
  if(id==="detail-overlay"){
    state.detailId=null;
    if(location.pathname.startsWith("/p/"))history.pushState({},"","/");
    document.title="Maruti Boards | Materials made for better spaces";
  }
}
function applySettings() {
  const name=state.settings.shop_name||"MARUTI BOARDS";
  $("#brand-name").textContent=name;$("#footer-brand-name").textContent=name;
  $("#about-copy").textContent=state.settings.about||"";
  $("#contact-address").textContent=state.settings.address||"Contact us to talk about your project.";
  const phone=(state.settings.phone||"").replace(/[^+\d]/g,"");
  const phone2=(state.settings.phone2||"").replace(/[^+\d]/g,"");
  const wa=(state.settings.whatsapp||state.settings.phone||"").replace(/\D/g,"");
  const call=$("#call-link"),call2=$("#call-link-2"),whatsapp=$("#whatsapp-link"),map=$("#map-link");
  call.classList.toggle("hidden",!phone);if(phone){call.href="tel:"+phone;$(".contact-number",call).textContent=state.settings.phone;}
  call2.classList.toggle("hidden",!phone2);if(phone2){call2.href="tel:"+phone2;$(".contact-number",call2).textContent=state.settings.phone2;}
  whatsapp.classList.toggle("hidden",!wa);if(wa)whatsapp.href="https://wa.me/"+wa;
  map.classList.toggle("hidden",!state.settings.maps_url);if(state.settings.maps_url)map.href=state.settings.maps_url;
  $("#year").textContent=new Date().getFullYear();
  const accountLink=$("#account-link");if(accountLink)accountLink.textContent=state.customer?.name||"Sign in";
  const palette={theme_pine_dark:"--pine-dark",theme_pine:"--pine",theme_gold:"--gold",theme_wood:"--wood",theme_paper:"--paper",theme_ink:"--ink"};
  for(const [key,variable] of Object.entries(palette)){
    const color=state.settings[key];if(/^#[0-9a-fA-F]{6}$/.test(color||""))document.documentElement.style.setProperty(variable,color);
  }
  const sections={show_announcement:".announcement",show_hero:".hero",show_trust:".trust-strip",show_feature:".feature-band",show_about:"#about",show_contact:"#contact",show_footer:".site-footer"};
  for(const [key,selector] of Object.entries(sections))$(selector)?.classList.toggle("site-section-hidden",state.settings[key]==="0");
  $$('a[href="#about"]').forEach(link=>link.classList.toggle("site-section-hidden",state.settings.show_about==="0"));
  $$('a[href="#contact"]').forEach(link=>link.classList.toggle("site-section-hidden",state.settings.show_contact==="0"));
}
function attachReveals(){
  if(state.settings.enable_animations==="0"){
    document.body.classList.remove("motion-ready");
    $$(".motion-reveal").forEach(element=>{element.classList.remove("motion-reveal","motion-in");delete element.dataset.motionBound;});
    revealObserver?.disconnect();revealObserver=null;return;
  }
  if(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches)return;
  document.body.classList.add("motion-ready");
  if(!revealObserver&&"IntersectionObserver" in window){
    revealObserver=new IntersectionObserver(entries=>entries.forEach(entry=>{
      if(entry.isIntersecting){entry.target.classList.add("motion-in");revealObserver.unobserve(entry.target);}
    }),{threshold:.12,rootMargin:"0px 0px -28px 0px"});
  }
  const selectors=".hero-copy,.hero-art,.trust-strip>div,.section-heading,.product-card,.feature-art,.feature-copy,.about-aside,.about-main,.contact-inner>div,.site-footer";
  $$(selectors).forEach(element=>{
    if(element.dataset.motionBound)return;
    element.dataset.motionBound="1";element.classList.add("motion-reveal");
    if(revealObserver)revealObserver.observe(element);else element.classList.add("motion-in");
  });
}
async function refreshCustomer(){
  try{
    const data=await api("/api/customer/me");state.customer=data.customer||null;
    state.addresses=state.customer?await api("/api/customer/addresses"):[];
    state.selectedAddressId=String(state.addresses.find(a=>a.is_default)?.id||state.addresses[0]?.id||"");
  }
  catch{state.customer=null;state.addresses=[];state.selectedAddressId="";}
  applySettings();
}
async function refreshCatalogue() {
  const data=await api("/api/public");
  const fingerprint=JSON.stringify(data);
  if(fingerprint===catalogueFingerprint)return;
  catalogueFingerprint=fingerprint;
  state.settings=data.settings;state.categories=data.categories;state.products=data.products;
  applySettings();renderCategories();renderProducts();saveCart();
  if(state.detailId&&!$("#detail-overlay").classList.contains("hidden"))openProduct(state.detailId,true);
}
function renderCategories() {
  $("#category-filters").innerHTML=[{id:"all",name:"All boards"},...state.categories].map(c=>
    `<button class="chip${String(state.category)===String(c.id)?" active":""}" type="button" data-category="${esc(c.id)}">${esc(c.name)}</button>`
  ).join("");
  window.MarutiI18n?.apply();
}
function matches(p) {
  const cat=state.category==="all"||String(p.category_id)===String(state.category);
  const q=state.query.toLowerCase().trim();
  const words=[p.name,p.category_name,p.brand,p.thickness,p.dimensions,p.specifications,p.description].join(" ").toLowerCase();
  return cat&&(!q||words.includes(q));
}
function art(p) {
  return `<div class="placeholder-stack"><span><b>MB</b></span></div>${p.images?.[0]?`<img src="${esc(p.images[0])}" alt="${esc(p.name)}" loading="lazy">`:""}`;
}
function quantitySelector(p, location) {
  const qty=Number(state.quantities[p.id]||0), pending=state.pending.has(p.id), noStock=!p.available;
  return `<div class="quantity-picker" data-quantity-picker="${esc(p.id)}" data-place="${location}" aria-busy="${state.pending.has(p.id)}">
    <div class="quick-quantity-row"><button type="button" data-quantity-step="-1" data-product="${esc(p.id)}" ${pending||qty===0?"disabled":""} aria-label="Decrease by one">−1</button>
    ${[1,2,5,10].map(n=>`<button type="button" data-quantity-step="${n}" data-product="${esc(p.id)}" ${pending||noStock?"disabled":""}>+${n}</button>`).join("")}
    <button type="button" data-quantity-reset="${esc(p.id)}" ${pending||qty===0?"disabled":""}>Reset</button></div>
    <div class="quantity-entry"><label>Selected <strong data-quantity-value="${esc(p.id)}">${qty}</strong></label>
    <input type="number" inputmode="numeric" min="0" max="100000" value="${qty}" data-quantity-input="${esc(p.id)}" aria-label="Select quantity for ${esc(p.name)}" ${pending||noStock?"disabled":""}>
    <button type="button" class="button button-soft add-to-cart" data-add-cart="${esc(p.id)}" ${pending||noStock||qty===0?"disabled":""}>Add to cart</button>
    <button type="button" class="button button-dark buy-now" data-buy-now="${esc(p.id)}" ${pending||noStock||qty===0?"disabled":""}>Buy now</button></div>
  </div>`;
}
function renderProducts() {
  const products=state.products.filter(matches),grid=$("#product-grid");
  grid.classList.toggle("list-view",state.listView);
  $("#results-label").textContent=`${products.length} ${products.length===1?"board":"boards"} to explore`;
  $("#empty-state").classList.toggle("hidden",products.length>0);
  grid.classList.toggle("hidden",products.length===0);
  grid.innerHTML=products.map(p=>{
    const specs=[p.brand,p.thickness,p.dimensions].filter(Boolean).slice(0,3);
    return `<article class="product-card">
      <button class="product-card-main" data-open-product="${esc(p.id)}" type="button" aria-label="View ${esc(p.name)}">
        <div class="product-image">${art(p)}<span class="product-badge ${p.available?"":"out"}">${p.available?"Available":"Out of stock"}</span>${p.featured?'<span class="product-badge featured">Featured</span>':""}</div>
        <div class="product-info"><span class="product-category">${esc(p.category_name||"Boards")}</span><h3 class="product-title">${esc(p.name)}</h3>
        <div class="product-specs">${specs.map(v=>`<span>${esc(v)}</span>`).join("")||"<span>Quality board</span>"}</div>
        <div class="product-card-bottom"><span class="availability ${p.available?"":"out"}">${p.available?"Available":"Out of stock"}</span>${p.price!==undefined?`<span class="product-price">${money(p.price)}</span>`:""}</div>
      </div></button>${quantitySelector(p,"card")}
    </article>`;
  }).join("");
  attachReveals();
  $$("#product-grid img").forEach(img=>img.addEventListener("error",()=>img.remove(),{once:true}));
  window.MarutiI18n?.apply();
}
function productById(id){return state.products.find(p=>p.id===id);}
function syncQuantity(id) {
  const p=productById(id);if(!p)return;
  const qty=Number(state.quantities[id]||0),pending=state.pending.has(id),noStock=!p.available;
  $$(`[data-quantity-value="${CSS.escape(id)}"]`).forEach(el=>el.textContent=qty);
  $$(`[data-quantity-input="${CSS.escape(id)}"]`).forEach(el=>{if(document.activeElement!==el)el.value=qty;el.disabled=pending||noStock;});
  $$(`[data-quantity-step][data-product="${CSS.escape(id)}"]`).forEach(el=>{
    el.disabled=pending||(el.dataset.quantityStep!=="-1"&&noStock)||(el.dataset.quantityStep==="-1"&&qty===0);
  });
  $$(`[data-quantity-reset="${CSS.escape(id)}"]`).forEach(el=>el.disabled=pending||qty===0);
  $$(`[data-add-cart="${CSS.escape(id)}"]`).forEach(el=>el.disabled=pending||noStock||qty===0);
  $$(`[data-buy-now="${CSS.escape(id)}"]`).forEach(el=>el.disabled=pending||noStock||qty===0);
  $$(`[data-quantity-picker="${CSS.escape(id)}"]`).forEach(el=>el.setAttribute("aria-busy",String(pending)));
}
async function validateQuantity(id,qty) {
  const result=await api("/api/selection/validate","POST",{items:[{product_id:id,quantity:qty}]});
  return result.valid;
}
async function changeDraft(id,candidate) {
  const p=productById(id);if(!p)return;
  if(state.pending.has(id))return;
  candidate=Math.max(0,Math.min(100000,Math.floor(Number(candidate)||0)));
  if(candidate>0&&!p.available)return notify("This board is out of stock.");
  if(candidate>0){
    state.pending.add(id);syncQuantity(id);
    try{
      if(!await validateQuantity(id,(Number(state.cart[id])||0)+candidate)){
        notify("That quantity is not available. Try a smaller amount.");return;
      }
      state.quantities[id]=candidate;
    }catch(e){notify(e.message);}
    finally{state.pending.delete(id);syncQuantity(id);}
  }else{
    state.pending.add(id);syncQuantity(id);
    try{if(await validateQuantity(id,0))state.quantities[id]=0;}
    catch(e){notify(e.message);}
    finally{state.pending.delete(id);syncQuantity(id);}
  }
}
async function addSelection(id) {
  const qty=Number(state.quantities[id]||0),p=productById(id);
  if(!qty||!p?.available)return;
  const next=(Number(state.cart[id])||0)+qty;
  state.pending.add(id);syncQuantity(id);
  try{
    if(!await validateQuantity(id,next)){notify("That quantity is not available. Try a smaller amount.");return;}
    state.cart[id]=next;state.quantities[id]=0;saveCart();syncQuantity(id);notify("Added to your selection.");
  }catch(e){notify(e.message);}
  finally{state.pending.delete(id);syncQuantity(id);}
}
async function buyNow(id) {
  const qty=Number(state.quantities[id]||0),p=productById(id);
  if(!qty||!p?.available)return;
  const next=(Number(state.cart[id])||0)+qty;
  state.pending.add(id);syncQuantity(id);
  try{
    if(!await validateQuantity(id,next)){notify("That quantity is not available. Try a smaller amount.");return;}
    state.cart[id]=next;state.quantities[id]=0;saveCart();syncQuantity(id);
    if(!state.customer){location.href="/account?next=checkout";return;}
    openCart();
  }catch(e){notify(e.message);}
  finally{state.pending.delete(id);syncQuantity(id);}
}
function openProduct(id,fromHistory=false) {
  const p=productById(id);if(!p)return;
  state.detailId=id;
  const photos=p.images?.length?p.images:[];
  const image=photos.length?`<img class="detail-main-photo" id="detail-main-photo" src="${esc(photos[0])}" alt="${esc(p.name)}">`:
    `<div class="detail-main-photo detail-fallback">${art(p)}</div>`;
  const specs=[["Category",p.category_name||"Boards"],["Brand",p.brand],["Thickness",p.thickness],["Dimensions",p.dimensions],["Specifications",p.specifications]].filter(([,v])=>v);
  $("#detail-content").innerHTML=`<div class="detail-layout"><div class="detail-photos">${image}${photos.length>1?`<div class="detail-thumbs">${photos.map((src,i)=>`<button type="button" data-photo="${esc(src)}" aria-label="Photo ${i+1}"><img src="${esc(src)}" alt=""></button>`).join("")}</div>`:""}</div>
    <div class="detail-copy"><span class="product-category">${esc(p.category_name||"Boards")}</span><h2 class="detail-title" id="detail-title">${esc(p.name)}</h2><span class="availability ${p.available?"":"out"}">${p.available?"Available":"Out of stock"}</span>
    ${p.description?`<p>${esc(p.description)}</p>`:""}<div class="detail-specs">${specs.map(([k,v])=>`<div><small>${esc(k)}</small><strong>${esc(v)}</strong></div>`).join("")}${p.price!==undefined?`<div><small>Price</small><strong>${money(p.price)}</strong></div>`:""}</div>
    ${quantitySelector(p,"detail")}<button class="share-button" type="button" data-share-product="${esc(p.id)}">Share this board ↗</button></div></div>`;
  if(photos.length)$("#detail-main-photo").addEventListener("error",e=>e.currentTarget.remove(),{once:true});
  openOverlay("detail-overlay");
  const path="/p/"+(p.slug||"board")+"-"+p.id.toLowerCase();
  if(!fromHistory&&location.pathname!==path)history.pushState({productId:id},"",path);
  document.title=`${p.name} | Maruti Boards`;
  window.MarutiI18n?.apply();
}
function renderCart() {
  const selected=Object.entries(state.cart).filter(([,qty])=>Number(qty)>0);
  const total=selected.reduce((sum,[,qty])=>sum+Number(qty),0);
  const holder=$("#cart-content");
  if(!selected.length){
    holder.innerHTML=`<div class="cart-empty"><strong>Your selection is ready to begin.</strong><br>Add boards from the catalogue and they’ll appear here.</div><a class="button button-dark" href="#catalogue" data-close="cart-overlay">Explore the catalogue</a>`;
    return;
  }
  const rows=selected.map(([id,qty])=>{
    const p=productById(id);
    return `<div class="cart-line"><div><strong>${esc(p?.name||"Board unavailable")}</strong><small>${esc(p?.category_name||"Boards")} · ${p?.available?"Available":"Out of stock"}</small></div>
      <div class="cart-line-actions"><div class="cart-qty-control"><button type="button" data-cart-step="-1" data-cart-product="${esc(id)}" aria-label="Decrease by one">−</button><input type="number" inputmode="numeric" min="1" max="100000" value="${Number(qty)}" data-cart-qty="${esc(id)}" aria-label="Selected quantity for ${esc(p?.name||"board")}"><button type="button" data-cart-step="1" data-cart-product="${esc(id)}" aria-label="Increase by one">+</button></div><button class="remove-line" type="button" data-remove-cart="${esc(id)}">Remove</button></div></div>`;
  }).join("");
  const savedOptions=state.addresses.map(a=>`<option value="${a.id}" ${String(a.id)===state.selectedAddressId?"selected":""}>${esc(a.label)} — ${esc(a.location)}${a.is_default?" · Default":""}</option>`).join("");
  const useSaved=state.customer&&state.addresses.length>0&&state.selectedAddressId;
  const addressForm=state.customer?`<div class="saved-address-select"><label>Delivery / project location${state.addresses.length?`<select id="delivery-address-select"><option value="">＋ Add a new address</option>${savedOptions}</select>`:""}</label>
    <button class="text-button address-new-button" type="button" data-new-address>＋ Add a new address</button></div>
    <div id="new-address-fields" class="new-address-fields ${useSaved?"hidden":""}"><label>Address name<input name="address_label" maxlength="50" value="Home" placeholder="Home, shop, site"></label><label>Delivery / project location<input name="delivery_location" maxlength="300" ${useSaved?"":"required"} autocomplete="street-address" placeholder="Area, city or write Store pickup"></label></div>`:
    `<label>Delivery / project location<input name="delivery_location" maxlength="300" autocomplete="street-address" placeholder="Area, city or write Store pickup"></label>`;
  holder.innerHTML=`<div class="cart-summary"><span>ORDER SUMMARY</span><strong>${total} ${total===1?"board":"boards"} <small>· ${selected.length} ${selected.length===1?"product":"products"}</small></strong></div>
    <div class="cart-lines">${rows}</div><form class="cart-form" id="enquiry-form">${state.customer?`<div class="account-order-note"><strong>Enquiry for ${esc(state.customer.name)}</strong><span>${esc(state.customer.email)} · ${esc(state.customer.phone)}</span></div>`:`<div class="account-order-note"><strong>Sign in to send your enquiry</strong><span>Your selection will stay saved while you sign in or create an account.</span><a href="/account?next=checkout">Sign in or create account ↗</a></div>`}
    ${addressForm}
    <label>Message <span class="form-footnote">(optional)</span><textarea name="message" maxlength="1200" placeholder="Tell us a little about your project"></textarea></label>
    <section class="voice-note-box" id="voice-recording-area"><div><strong>Record a voice note <span class="form-footnote">(optional)</span></strong><p>Your recording is shared with the shop team for this enquiry. Up to 90 seconds.</p></div><div class="voice-note-actions"><button class="button button-soft" type="button" data-voice-record ${state.customer?"":"disabled"}>● Start recording</button><button class="button button-dark hidden" type="button" data-voice-stop>Stop</button><button class="text-button hidden" type="button" data-voice-remove>Remove</button><span class="voice-recording-time" data-voice-time></span></div><audio class="voice-preview hidden" data-voice-preview controls></audio></section>
    <div class="order-summary-confirm"><span>${selected.length} products</span><strong>${total} boards selected</strong></div>
    <button class="button button-dark" type="submit">Send product enquiry <span>↗</span></button><span class="form-footnote">Stock is checked again when you submit. The shop confirms an order before stock changes.</span></form>`;
  renderVoiceControls();window.MarutiI18n?.apply();
}
function renderVoiceControls(){
  const area=$("#voice-recording-area");if(!area)return;
  const recording=Boolean(state.recorder&&state.recorder.state==="recording");
  $("[data-voice-record]",area).classList.toggle("hidden",recording||Boolean(state.voiceBlob));
  $("[data-voice-stop]",area).classList.toggle("hidden",!recording);
  $("[data-voice-remove]",area).classList.toggle("hidden",!state.voiceBlob);
  const preview=$("[data-voice-preview]",area);preview.classList.toggle("hidden",!state.voiceBlob);
  if(state.voiceBlob&&preview.src!==state.voiceUrl){if(state.voiceUrl)URL.revokeObjectURL(state.voiceUrl);state.voiceUrl=URL.createObjectURL(state.voiceBlob);preview.src=state.voiceUrl;}
  if(!state.voiceBlob)preview.removeAttribute("src");
  const timer=$("[data-voice-time]",area);
  if(recording){const seconds=Math.min(90,Math.floor((Date.now()-state.recordingStarted)/1000));timer.textContent=`Recording ${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,"0")} / 1:30`;}
  else timer.textContent=state.voiceBlob?`Voice note ready · ${state.voiceDuration}s`:"";
  const submit=$("#enquiry-form [type=submit]");if(submit)submit.disabled=recording||state.submitting;
}
async function startVoiceRecording(){
  if(!state.customer){location.href="/account?next=checkout";return;}
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){notify("Voice recording is not supported in this browser.");return;}
  try{
    const stream=await navigator.mediaDevices.getUserMedia({audio:true});state.recordingStream=stream;
    const types=["audio/webm;codecs=opus","audio/webm","audio/ogg;codecs=opus","audio/mp4"];
    const mimeType=types.find(type=>MediaRecorder.isTypeSupported?.(type));
    state.recorder=mimeType?new MediaRecorder(stream,{mimeType}):new MediaRecorder(stream);
    const chunks=[];state.recorder.ondataavailable=e=>{if(e.data?.size)chunks.push(e.data);};
    state.recordingStarted=Date.now();
    state.recorder.onstop=async()=>{
      clearInterval(state.recordingTimer);state.recordingTimer=null;state.recordingStream?.getTracks().forEach(track=>track.stop());state.recordingStream=null;
      const blob=new Blob(chunks,{type:state.recorder?.mimeType||chunks[0]?.type||"audio/webm"});
      const duration=Math.min(90,Math.max(1,Math.ceil((Date.now()-state.recordingStarted)/1000)));state.recorder=null;
      if(blob.size>5*1024*1024){state.voiceBlob=null;state.voiceData="";state.voiceDuration=0;notify("That recording is over 5 MB. Please record a shorter note.");}
      else if(blob.size){
        state.voiceBlob=blob;state.voiceDuration=duration;
        state.voiceData=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error("Could not read the recording."));reader.readAsDataURL(blob);});
      }
      renderVoiceControls();
    };
    state.recorder.start();renderVoiceControls();
    state.recordingTimer=setInterval(()=>{renderVoiceControls();if(Date.now()-state.recordingStarted>=90000)stopVoiceRecording();},500);
  }catch(error){state.recordingStream?.getTracks().forEach(track=>track.stop());state.recordingStream=null;notify(error.name==="NotAllowedError"?"Allow microphone access to record a voice note.":"Could not start recording.");}
}
function stopVoiceRecording(){if(state.recorder?.state==="recording")state.recorder.stop();}
async function changeCartQty(id,qty) {
  const p=productById(id);
  if(state.pending.has(id))return;
  if(qty<=0){
    state.pending.add(id);
    try{await validateQuantity(id,0);delete state.cart[id];saveCart();}
    catch(e){notify(e.message);}
    finally{state.pending.delete(id);renderCart();}
    return;
  }
  if(!p?.available){notify("This board is out of stock. Remove it from your selection.");return;}
  state.pending.add(id);
  try{
    if(!await validateQuantity(id,qty)){notify("That quantity is not available. Try a smaller amount.");renderCart();return;}
    state.cart[id]=qty;saveCart();renderCart();
  }catch(e){notify(e.message);renderCart();}
  finally{state.pending.delete(id);renderCart();}
}
function openCart(){renderCart();openOverlay("cart-overlay");}

document.addEventListener("click",async event=>{
  const button=event.target.closest("button,a");
  const cardMain=event.target.closest("[data-open-product]");
  if(cardMain){openProduct(cardMain.dataset.openProduct);return;}
  if(!button)return;
  try{
    if(button.classList.contains("cart-open"))return openCart();
    if(button.dataset.close){closeOverlay(button.dataset.close);return;}
    if(button.dataset.category!==undefined){state.category=button.dataset.category;renderCategories();renderProducts();return;}
    if(button.dataset.quantityStep){const id=button.dataset.product;return changeDraft(id,(Number(state.quantities[id])||0)+Number(button.dataset.quantityStep));}
    if(button.dataset.quantityReset){return changeDraft(button.dataset.quantityReset,0);}
    if(button.dataset.addCart)return addSelection(button.dataset.addCart);
    if(button.dataset.buyNow)return buyNow(button.dataset.buyNow);
    if(button.hasAttribute("data-new-address")){
      state.selectedAddressId="";const select=$("#delivery-address-select");if(select)select.value="";
      const fields=$("#new-address-fields");fields?.classList.remove("hidden");
      const labelInput=$("[name=address_label]",fields||document);if(labelInput)labelInput.focus();
      const locationInput=$("[name=delivery_location]",fields||document);if(locationInput)locationInput.required=true;return;
    }
    if(button.hasAttribute("data-voice-record"))return startVoiceRecording();
    if(button.hasAttribute("data-voice-stop"))return stopVoiceRecording();
    if(button.hasAttribute("data-voice-remove")){state.voiceBlob=null;state.voiceData="";state.voiceDuration=0;renderVoiceControls();return;}
    if(button.dataset.cartStep){const id=button.dataset.cartProduct;return changeCartQty(id,(Number(state.cart[id])||0)+Number(button.dataset.cartStep));}
    if(button.dataset.removeCart)return changeCartQty(button.dataset.removeCart,0);
    if(button.dataset.photo){const main=$("#detail-main-photo");if(main)main.src=button.dataset.photo;return;}
    if(button.dataset.shareProduct){
      const p=productById(button.dataset.shareProduct),url=location.origin+"/p/"+(p.slug||"board")+"-"+p.id.toLowerCase();
      if(navigator.share)await navigator.share({title:p.name+" | Maruti Boards",text:"Take a look at this board from Maruti Boards.",url});
      else{await navigator.clipboard.writeText(url);notify("Product link copied.");}return;
    }
    if(button.id==="clear-filters"){state.category="all";state.query="";$("#search-input").value="";renderCategories();renderProducts();return;}
    if(button.classList.contains("view-button")){
      state.listView=button.textContent.trim()==="☰";$$(".view-button").forEach(b=>b.classList.toggle("active",b===button));renderProducts();return;
    }
    if(button.id==="privacy-open")return openOverlay("privacy-overlay");
  }catch(e){if(e.name!=="AbortError")notify(e.message||"Could not complete that action.");}
});
document.addEventListener("change",async event=>{
  const qtyInput=event.target;
  if(qtyInput.matches("[data-quantity-input]"))return changeDraft(qtyInput.dataset.quantityInput,qtyInput.value);
  if(qtyInput.matches("[data-cart-qty]"))return changeCartQty(qtyInput.dataset.cartQty,Number(qtyInput.value));
  if(qtyInput.id==="delivery-address-select"){
    state.selectedAddressId=qtyInput.value;const fields=$("#new-address-fields"),isNew=!qtyInput.value;
    fields?.classList.toggle("hidden",!isNew);const locationInput=$("[name=delivery_location]",fields||document);if(locationInput)locationInput.required=isNew;
  }
});
document.addEventListener("input",event=>{
  if(event.target.id==="search-input"){state.query=event.target.value;renderProducts();}
});
document.addEventListener("submit",async event=>{
  if(event.target.id!=="enquiry-form")return;
  event.preventDefault();
  const form=event.target,submit=$('button[type="submit"]',form);state.submitting=true;submit.disabled=true;
  try{
    const fd=new FormData(form),items=Object.entries(state.cart).map(([product_id,quantity])=>({product_id,quantity:Number(quantity)}));
    const validation=await api("/api/selection/validate","POST",{items});
    if(!validation.valid)throw new Error(validation.message||"One or more quantities are no longer available.");
    if(!state.customer){location.href="/account?next=checkout";return;}
    const payload={message:fd.get("message"),items};
    if(state.selectedAddressId)payload.address_id=Number(state.selectedAddressId);
    else{payload.delivery_location=fd.get("delivery_location");payload.address_label=fd.get("address_label")||"Home";}
    if(state.voiceData){payload.voice_note=state.voiceData;payload.voice_duration=state.voiceDuration;}
    const result=await api("/api/enquiries","POST",payload);
    state.cart={};state.voiceBlob=null;state.voiceData="";state.voiceDuration=0;state.submitting=false;saveCart();closeOverlay("cart-overlay");await refreshCustomer();await refreshCatalogue().catch(()=>{});
    const phone=(state.settings.phone||"").replace(/[^+\d]/g,"");const phone2=(state.settings.phone2||"").replace(/[^+\d]/g,"");const wa=(state.settings.whatsapp||state.settings.phone||"").replace(/\D/g,"");
    const contact=[phone?`<a class="button button-soft" href="tel:${esc(phone)}">Call ${esc(state.settings.phone)}</a>`:"",phone2?`<a class="button button-soft" href="tel:${esc(phone2)}">Call ${esc(state.settings.phone2)}</a>`:"",wa?`<a class="button button-dark" href="https://wa.me/${esc(wa)}" target="_blank" rel="noreferrer">WhatsApp us</a>`:""].filter(Boolean).join("");
    $("#success-content").innerHTML=`<span class="eyebrow"><span class="eyebrow-line"></span> ENQUIRY SENT</span><h2 id="success-title">Thank you.</h2><p>Your request ${esc(result.id)} has been sent to the shop. For more questions, contact us here:</p><div class="success-contact-actions">${contact||"<span>Contact details will appear here.</span>"}</div><button class="button button-soft" type="button" data-close="success-overlay">Back to catalogue</button>`;
    window.MarutiI18n?.apply();openOverlay("success-overlay");
  }catch(e){notify(e.message);state.submitting=false;submit.disabled=false;}
});
document.addEventListener("keydown",event=>{
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="k"){event.preventDefault();$("#search-input").focus();$("#catalogue").scrollIntoView({behavior:"smooth"});}
  if(event.key==="Escape")$$(".overlay:not(.hidden)").forEach(el=>closeOverlay(el.id));
  if(event.key==="Enter"&&event.target.matches("[data-open-product]"))openProduct(event.target.dataset.openProduct);
});
document.addEventListener("click",event=>{const overlay=event.target.classList?.contains("overlay")?event.target:null;if(overlay)closeOverlay(overlay.id);});
window.addEventListener("popstate",()=>{
  const match=location.pathname.match(/^\/p\/.*-(mb-[a-z0-9-]+)$/i);
  if(match){const p=state.products.find(x=>x.id.toLowerCase()===match[1].toLowerCase());if(p)openProduct(p.id,true);}
  else if(!$("#detail-overlay").classList.contains("hidden"))closeOverlay("detail-overlay");
});
async function init(){
  attachReveals();
  $("#cart-count").textContent=Object.values(state.cart).reduce((sum,qty)=>sum+Number(qty||0),0);
  await refreshCustomer();
  try{await refreshCatalogue();}catch(e){notify("The catalogue could not load. Refresh this page to try again.");}
  if(new URLSearchParams(location.search).get("checkout")==="1")openCart();
  const match=location.pathname.match(/^\/p\/.*-(mb-[a-z0-9-]+)$/i);
  if(match){const p=state.products.find(x=>x.id.toLowerCase()===match[1].toLowerCase());if(p)openProduct(p.id,true);}
  setInterval(()=>{if(document.visibilityState==="visible")refreshCatalogue().catch(()=>{});},8000);
  document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible")refreshCatalogue().catch(()=>{});});
}
init();
