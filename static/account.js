const $=(selector,root=document)=>root.querySelector(selector);
let toastTimer;
let accountOrders=[];
let accountAddresses=[];
async function api(path,method="GET",data=undefined){
  const options={method,credentials:"same-origin",headers:{}};
  if(data!==undefined){options.headers["Content-Type"]="application/json";options.body=JSON.stringify(data);}
  const response=await fetch(path,options),body=await response.json().catch(()=>({}));
  if(!response.ok)throw new Error(body.error||"Please try again.");
  return body;
}
function esc(value){return String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function message(text=""){const box=$("#account-message");if(!box)return;box.textContent=text;box.classList.toggle("show",Boolean(text));window.MarutiI18n?.apply();}
function toast(text){const node=$("#account-toast");node.textContent=text;node.classList.add("show");window.MarutiI18n?.apply();clearTimeout(toastTimer);toastTimer=setTimeout(()=>node.classList.remove("show"),2600);}
function redirectAfterSignIn(){const next=new URLSearchParams(location.search).get("next");location.replace(next==="checkout"?"/?checkout=1":"/");}
function formatDate(value){const date=new Date(value);return Number.isNaN(date.valueOf())?value:date.toLocaleDateString("en-IN",{day:"numeric",month:"short",year:"numeric"});}
function renderForms(tab="signin",error=""){
  const box=$("#account-card");
  box.innerHTML=`<div class="account-tabs" role="tablist"><button type="button" data-tab="signin" class="${tab==="signin"?"active":""}" role="tab" aria-selected="${tab==="signin"}">Sign in</button><button type="button" data-tab="register" class="${tab==="register"?"active":""}" role="tab" aria-selected="${tab==="register"}">Create account</button></div>
    <div class="account-message ${error?"show":""}" id="account-message">${esc(error)}</div>
    ${tab==="signin"?`<h2>Good to see you.</h2><p>Sign in with the phone number or email you used when creating your account.</p><form class="account-form" id="signin-form"><label>Email or phone number<input name="identity" required autocomplete="username" placeholder="name@gmail.com or phone number"></label><label>Password<input name="password" type="password" required autocomplete="current-password" placeholder="Your password"></label><button class="button button-dark" type="submit">Sign in <span>↗</span></button></form><button class="account-switch" type="button" data-tab="register">New here? Create an account</button>`:
    `<h2>Create your account.</h2><p>Enter your contact details so the shop can follow up on your board enquiry.</p><form class="account-form" id="register-form"><label>Your name<input name="name" required minlength="2" maxlength="100" autocomplete="name" placeholder="Full name"></label><label>Email address<input name="email" type="email" required maxlength="254" autocomplete="email" placeholder="name@gmail.com"></label><label>Phone number<input name="phone" type="tel" required minlength="10" maxlength="25" autocomplete="tel" placeholder="9755042177"></label><label>Create password<input name="password" type="password" required minlength="8" maxlength="200" autocomplete="new-password" placeholder="At least 8 characters"></label><label>Confirm password<input name="confirm_password" type="password" required minlength="8" maxlength="200" autocomplete="new-password" placeholder="Enter it again"></label><button class="button button-dark" type="submit">Create account <span>↗</span></button></form><button class="account-switch" type="button" data-tab="signin">Already have an account? Sign in</button>`}`;
  window.MarutiI18n?.apply();
}
function renderProfile(customer){
  const orderCards=accountOrders.length?accountOrders.map(order=>`<article class="account-order-card"><div class="account-order-head"><span><strong>${esc(order.id)}</strong><small>${esc(formatDate(order.created_at))}</small></span><b class="account-order-status status-${esc(order.status.toLowerCase())}">${esc(order.status)}</b></div><p class="account-order-location">Delivery / project location: ${esc(order.delivery_location||"—")}</p><div class="account-order-items">${order.items.map(item=>`<span>${esc(item.product_name)} <b>× ${Number(item.quantity)}</b></span>`).join("")}</div><button class="button button-soft account-repeat-button" type="button" data-repeat-order="${esc(order.id)}" ${order.items.some(item=>!item.product_id)?"disabled":""}>Repeat this order ↗</button></article>`).join(""):'<div class="account-orders-empty">No previous enquiries yet. Your submitted selections will appear here.</div>';
  const addressCards=accountAddresses.length?accountAddresses.map(address=>`<article class="account-address-card"><div><strong>${esc(address.label)} ${address.is_default?'<small class="address-default">Default</small>':''}</strong><p>${esc(address.location)}</p></div><div class="account-address-actions">${address.is_default?"":`<button class="button button-soft" type="button" data-default-address="${address.id}">Make default</button>`}<button class="text-button" type="button" data-delete-address="${address.id}">Remove</button></div></article>`).join(""):'<div class="account-orders-empty">Addresses are saved automatically when you send an enquiry.</div>';
  $("#account-card").innerHTML=`<div class="eyebrow"><span class="eyebrow-line"></span> YOUR ACCOUNT</div><h2>Welcome, ${esc(customer.name)}.</h2><p>Your contact details are ready for your next enquiry.</p><div class="account-profile"><div><small>NAME</small><strong>${esc(customer.name)}</strong></div><div><small>EMAIL</small><strong>${esc(customer.email)}</strong></div><div><small>PHONE</small><strong>${esc(customer.phone)}</strong></div></div><div class="account-profile-actions"><a class="button button-dark" href="/?checkout=1">Continue to my selection ↗</a><button class="button button-soft" type="button" id="signout-button">Sign out</button></div><section class="account-addresses"><div class="account-orders-title"><h3>Saved delivery addresses</h3><button class="button button-soft" type="button" id="show-address-form">＋ Add a new address</button></div><div class="account-address-list">${addressCards}</div><form class="account-address-form hidden" id="address-form"><label>Address name<input name="label" required maxlength="50" value="Home" placeholder="Home, shop, site"></label><label>New address<input name="location" required maxlength="300" autocomplete="street-address" placeholder="Area, city or write Store pickup"></label><label class="address-default-check"><input type="checkbox" name="is_default"> Make this my default address</label><button class="button button-dark" type="submit">Save address</button></form></section><section class="account-orders"><div class="account-orders-title"><h3>Previous orders & enquiries</h3><span>${accountOrders.length}</span></div>${orderCards}</section>`;
  window.MarutiI18n?.apply();
}
document.addEventListener("click",async event=>{
  if(event.target.closest("#show-address-form")){const form=$("#address-form");form.classList.toggle("hidden");form.querySelector('[name="location"]')?.focus();return;}
  const makeDefault=event.target.closest("[data-default-address]");
  if(makeDefault){makeDefault.disabled=true;try{await api(`/api/customer/addresses/${makeDefault.dataset.defaultAddress}/default`,"POST",{});accountAddresses=await api("/api/customer/addresses");const me=await api("/api/customer/me");renderProfile(me.customer);toast("Default address updated.");}catch(error){makeDefault.disabled=false;toast(error.message);}return;}
  const removeAddress=event.target.closest("[data-delete-address]");
  if(removeAddress){removeAddress.disabled=true;try{await api(`/api/customer/addresses/${removeAddress.dataset.deleteAddress}`,"DELETE");accountAddresses=await api("/api/customer/addresses");const me=await api("/api/customer/me");renderProfile(me.customer);toast("Address removed.");}catch(error){removeAddress.disabled=false;toast(error.message);}return;}
  const repeat=event.target.closest("[data-repeat-order]");
  if(repeat){
    const order=accountOrders.find(item=>item.id===repeat.dataset.repeatOrder);if(!order)return;
    repeat.disabled=true;repeat.textContent="Checking availability…";
    try{
      if(order.items.some(item=>!item.product_id))throw new Error("Some boards from this old enquiry are no longer in the catalogue.");
      const cart=JSON.parse(localStorage.getItem("maruti-selection")||"{}");
      for(const item of order.items)cart[item.product_id]=(Number(cart[item.product_id])||0)+Number(item.quantity);
      const items=Object.entries(cart).filter(([,quantity])=>Number(quantity)>0).map(([product_id,quantity])=>({product_id,quantity:Number(quantity)}));
      const check=await api("/api/selection/validate","POST",{items});
      if(!check.valid)throw new Error("A board or quantity from this selection is no longer available. Adjust your selection on the catalogue and try again.");
      localStorage.setItem("maruti-selection",JSON.stringify(cart));
      repeat.textContent="Opening your selection…";toast("Previous selection added to your cart.");
      setTimeout(()=>location.assign("/?checkout=1"),450);
    }catch(error){repeat.disabled=false;repeat.textContent="Repeat this order ↗";toast(error.message);}
    return;
  }
  const tab=event.target.closest("[data-tab]");
  if(tab){renderForms(tab.dataset.tab);return;}
  if(event.target.id==="signout-button"){
    try{await api("/api/customer/logout","POST",{});renderForms("signin");toast("You have signed out.");}
    catch(error){toast(error.message);}
  }
});
document.addEventListener("submit",async event=>{
  const form=event.target;
  if(form.id==="address-form"){
    event.preventDefault();const button=form.querySelector('[type="submit"]');button.disabled=true;
    try{const fd=new FormData(form);await api("/api/customer/addresses","POST",{label:fd.get("label"),location:fd.get("location"),is_default:fd.get("is_default")==="on"});accountAddresses=await api("/api/customer/addresses");const me=await api("/api/customer/me");renderProfile(me.customer);toast("Address saved for your next enquiry.");}
    catch(error){toast(error.message);button.disabled=false;}return;
  }
  if(form.id!=="signin-form"&&form.id!=="register-form")return;
  event.preventDefault();message("");const submit=form.querySelector("[type=submit]");submit.disabled=true;
  try{
    const fd=new FormData(form);let result;
    if(form.id==="signin-form")result=await api("/api/customer/login","POST",{identity:fd.get("identity"),password:fd.get("password")});
    else{
      if(fd.get("password")!==fd.get("confirm_password"))throw new Error("The passwords do not match.");
      result=await api("/api/customer/register","POST",{name:fd.get("name"),email:fd.get("email"),phone:fd.get("phone"),password:fd.get("password")});
    }
    if(result.customer)redirectAfterSignIn();
  }catch(error){message(error.message);submit.disabled=false;}
});
async function init(){
  try{const result=await api("/api/customer/me");if(result.customer){accountOrders=await api("/api/customer/orders");accountAddresses=await api("/api/customer/addresses");renderProfile(result.customer);}else renderForms("signin");}
  catch{renderForms("signin","Could not load your account. Please refresh the page.");}
}
init();
