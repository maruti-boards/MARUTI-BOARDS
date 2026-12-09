const $ = (selector, root=document) => root.querySelector(selector);
const $$ = (selector, root=document) => [...root.querySelectorAll(selector)];
const app=$("#admin-app"), state={admin:null,page:"dashboard",edit:null};
let toastTimer;

function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function dateText(v){if(!v)return "—";const d=new Date(v);return Number.isNaN(d.valueOf())?v:d.toLocaleString("en-IN",{dateStyle:"medium",timeStyle:"short"});}
function notify(message){
  const el=$("#admin-toast");el.textContent=message;el.classList.add("show");
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove("show"),3000);
}
async function api(path,method="GET",payload=undefined){
  const options={method,credentials:"same-origin",headers:{}};
  if(payload!==undefined){options.headers["Content-Type"]="application/json";options.body=JSON.stringify(payload);}
  const response=await fetch(path,options),type=response.headers.get("content-type")||"";
  const data=type.includes("application/json")?await response.json():null;
  if(!response.ok)throw new Error(data?.error||"The request could not be completed.");
  return data;
}
function loading(){app.innerHTML='<div class="admin-loading"><span class="loader"></span><p>Opening your workspace…</p></div>';}
async function start(){
  loading();
  try{
    const me=await api("/api/me");state.admin=me.admin;
    if(state.admin)renderWorkspace();else renderGate();
  }catch(e){app.innerHTML=`<section class="admin-gate"><div class="eyebrow"><span class="eyebrow-line"></span> MARUTI BOARDS</div><h1>Can’t connect yet.</h1><p>${esc(e.message)}</p><button class="button button-dark" data-retry>Try again</button></section>`;}
}
function renderGate(error=""){
  app.innerHTML=`<section class="admin-gate"><div class="admin-gate-mark"><img src="/brand-logo.jpeg" alt="Maruti Boards"></div>
    <div class="eyebrow"><span class="eyebrow-line"></span> SECURE ADMIN ACCESS</div>
    <h1>Enter the admin code.</h1>
    <p>Use the shop’s private access code to manage boards, categories, enquiries and stock.</p>
    ${error?`<div class="admin-error">${esc(error)}</div>`:""}
    <form id="gate-form"><label class="admin-form-field">Admin code<input name="code" type="password" maxlength="200" autocomplete="current-password" required></label>
    <button class="button button-dark" type="submit">Open admin panel <span>↗</span></button></form>
    <p class="admin-gate-foot">Your catalogue and customer enquiries are only available after sign-in.</p></section>`;
}
const NAV=[["dashboard","▦","Overview"],["products","▧","Products"],["categories","◇","Categories"],["enquiries","↗","Enquiries"],["inventory","↕","Stock history"],["settings","⚙","Store settings"]];
async function renderWorkspace(){
  if(!state.admin)return renderGate();
  app.innerHTML=`<div class="admin-workspace"><aside class="admin-sidebar">
    <div class="admin-sidebar-brand"><img src="/brand-logo.jpeg" alt=""><span><strong>MARUTI BOARDS</strong><small>ADMIN PANEL</small></span></div>
    <div class="admin-sidebar-label">Workspace</div>
    <nav class="admin-sidebar-nav">${NAV.map(([id,icon,label])=>`<button type="button" data-page="${id}" class="${id===state.page?"active":""}"><span>${icon}</span>${label}</button>`).join("")}</nav>
    <div class="admin-sidebar-footer">Signed in as ${esc(state.admin.username)}<br>Keep your access details private.<button type="button" data-logout>Sign out ↗</button></div>
    </aside><section class="admin-work-main"><div class="admin-page-top"><small>MARUTI BOARDS / ${esc(state.page.replace("-"," ").toUpperCase())}</small><strong>${esc(state.admin.username)}</strong></div><div id="admin-view"><div class="admin-empty-state">Loading workspace…</div></div></section></div>`;
  await renderPage();
}
function pageHead(title,subtitle,action=""){
  return `<div class="admin-page-head"><div><h1>${esc(title)}</h1><p class="admin-subtitle">${esc(subtitle)}</p></div>${action}</div>`;
}
function stat(label,value,note){return `<div class="admin-stat"><small>${esc(label)}</small><strong>${value}</strong><span>${esc(note)}</span></div>`;}
function table(rows,columns){
  if(!rows.length)return '<div class="admin-empty-state">Nothing to show yet.</div>';
  return `<div class="admin-table-wrap"><table class="admin-table"><thead><tr>${columns.map(([label])=>`<th>${esc(label)}</th>`).join("")}</tr></thead><tbody>${rows.map(row=>`<tr>${columns.map(([,key])=>`<td>${key==="status"?`<span class="admin-status ${row[key]==="Pending"?"pending":row[key]==="Cancelled"?"cancelled":""}">${esc(row[key])}</span>`:`${esc(key.includes("created")?dateText(row[key]):row[key]??"—")}`}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
function statusActions(order){
  const actions=[
    ["Pending","◷",order.status==="Pending"],
    ["Confirmed","✓",["Pending","Cancelled"].includes(order.status)],
    ["Processing","↗",order.status==="Confirmed"||order.status==="Processing"],
    ["Completed","✓✓",order.status==="Processing"||order.status==="Completed"],
    ["Cancelled","×",["Pending","Confirmed","Processing"].includes(order.status)]
  ];
  return actions.map(([label,icon,allowed])=>{
    const current=order.status===label;
    return `<button type="button" class="admin-status-button status-${label.toLowerCase()}${current?" is-current":""}" data-enquiry-id="${esc(order.id)}" data-status-choice="${label}" aria-pressed="${current}" ${!allowed||current?"disabled":""}><span aria-hidden="true">${icon}</span>${label}</button>`;
  }).join("");
}
function field(label,name,value="",type="text",full=false){
  return `<label class="admin-form-field${full?" full":""}">${esc(label)}<input name="${esc(name)}" type="${esc(type)}" value="${esc(value??"")}" maxlength="500"></label>`;
}
function checkField(name,label,value,note="Show this section on the customer website"){
  return `<label class="admin-visibility-toggle"><input type="checkbox" name="${name}" ${value!=="0"?"checked":""}><span><strong>${esc(label)}</strong><small>${esc(note)}</small></span></label>`;
}
function colorField(name,label,value){
  const safe=/^#[0-9a-fA-F]{6}$/.test(value||"")?value:"#24332a";
  return `<label class="admin-color-field"><span>${esc(label)}</span><input type="color" name="${name}" value="${safe}"></label>`;
}
const PALETTES={
  forest:{theme_pine_dark:"#24332a",theme_pine:"#394a3d",theme_gold:"#ca9d60",theme_wood:"#865332",theme_paper:"#f6f4ef",theme_ink:"#262721"},
  walnut:{theme_pine_dark:"#3b2c24",theme_pine:"#66503e",theme_gold:"#c28a4b",theme_wood:"#784b2c",theme_paper:"#f7f1e8",theme_ink:"#302923"},
  charcoal:{theme_pine_dark:"#202a32",theme_pine:"#3d535f",theme_gold:"#d0a45f",theme_wood:"#80624a",theme_paper:"#f1f3f4",theme_ink:"#22282d"}
};
function updatePalettePreview(){
  const preview=$("#palette-preview");if(!preview)return;
  const colors=["theme_pine_dark","theme_pine","theme_gold","theme_wood","theme_paper","theme_ink"].map(key=>$(`[name="${key}"]`)?.value||"#ccc");
  preview.innerHTML=colors.map(color=>`<span style="background:${color}"></span>`).join("");
}
function bindPaletteControls(){
  $$('[name^="theme_"]').forEach(input=>input.addEventListener("input",updatePalettePreview));
  $$('[data-palette]').forEach(button=>button.addEventListener("click",()=>{
    const palette=PALETTES[button.dataset.palette];if(!palette)return;
    Object.entries(palette).forEach(([key,value])=>{const input=$(`[name="${key}"]`);if(input)input.value=value;});
    updatePalettePreview();notify("Palette preview updated. Save to publish it.");
  }));
  updatePalettePreview();
}
async function renderPage(){
  const view=$("#admin-view");if(!view)return;
  try{
    if(state.page==="dashboard"){
      const d=await api("/api/admin/dashboard"),c=d.counts;
      view.innerHTML=`${pageHead("Your shop at a glance.","Keep the catalogue fresh and every enquiry moving.")}
      <div class="admin-stat-grid">${stat("Products",c.products,"In your catalogue")}${stat("Categories",c.categories,"Ways to browse")}${stat("Available boards",c.available,"Visible to customers")}${stat("Out of stock",c.out_of_stock,"Still listed for customers")}${stat("Total board stock",c.total_stock,"Across all products")}${stat("Pending enquiries",c.pending,"Waiting for review")}</div>
      <div class="admin-section-heading"><h2>Recently added products</h2><button class="admin-small-button" data-page="products">Manage products ↗</button></div>
      ${table(d.recent_products,[["Product","name"],["Category","category_name"],["Stock","stock"],["Added","created_at"]])}
      <div class="admin-section-heading"><h2>Recent customer enquiries</h2><button class="admin-small-button" data-page="enquiries">View enquiries ↗</button></div>
      ${table(d.recent_enquiries,[["Customer","customer_name"],["Email","customer_email"],["Phone","phone"],["Location","delivery_location"],["Status","status"],["Received","created_at"]])}`;
    }else if(state.page==="products"){
      const [products,cats]=await Promise.all([api("/api/admin/products"),api("/api/admin/categories")]);
      if(state.edit?.type==="product"){view.innerHTML=productForm(state.edit.id?products.find(p=>p.id===state.edit.id):null,cats);bindPreviews();return;}
      view.innerHTML=`${pageHead("Products","Add boards, update details and keep stock current.",'<button class="button button-dark" data-new-product type="button">＋ Add a product</button>')}
      <div class="admin-toolbar"><input class="admin-search" id="product-search" placeholder="Search products…"><span class="admin-inline-help">${products.length} products</span></div>
      ${products.length?`<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Product</th><th>Category</th><th>Stock</th><th>Availability</th><th>Visibility</th><th></th></tr></thead><tbody>${products.map(p=>`<tr data-product-row="${esc(p.name.toLowerCase())}"><td><strong>${esc(p.name)}</strong><small>${esc(p.id)}</small></td><td>${esc(p.category_name||"—")}</td><td>${p.stock}</td><td><span class="admin-status ${p.stock===0?"cancelled":""}">${p.stock>0?"Available":"Out of stock"}</span></td><td>${p.active?"Active":"Hidden"}</td><td><div class="admin-actions"><button class="admin-small-button" data-edit-product="${esc(p.id)}">Edit</button><button class="admin-small-button danger" data-delete-product="${esc(p.id)}">Delete</button></div></td></tr>`).join("")}</tbody></table></div>`:'<div class="admin-empty-state">No products yet. Add your first board to start your catalogue.</div>'}`;
    }else if(state.page==="categories"){
      const cats=await api("/api/admin/categories");
      if(state.edit?.type==="category"){view.innerHTML=categoryForm(cats.find(c=>String(c.id)===String(state.edit.id))||null);bindPreviews();return;}
      view.innerHTML=`${pageHead("Categories","Organise the catalogue so customers can find the right boards.",'<button class="button button-dark" data-new-category type="button">＋ Add a category</button>')}
      ${cats.length?`<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Category</th><th>Description</th><th>Products</th><th></th></tr></thead><tbody>${cats.map(c=>`<tr><td><strong>${esc(c.name)}</strong></td><td>${esc(c.description||"—")}</td><td>${c.product_count}</td><td><div class="admin-actions"><button class="admin-small-button" data-edit-category="${c.id}">Edit</button><button class="admin-small-button danger" data-delete-category="${c.id}">Delete</button></div></td></tr>`).join("")}</tbody></table></div>`:'<div class="admin-empty-state">No categories found.</div>'}`;
    }else if(state.page==="enquiries"){
      const orders=await api("/api/admin/enquiries");
      view.innerHTML=`${pageHead("Customer enquiries","Review each request. Confirm when you’re ready to commit stock.",'<a class="button button-soft" href="/api/admin/enquiries.csv" target="_blank" rel="noreferrer">Download CSV ↓</a>')}
      ${orders.length?orders.map(o=>`<article class="admin-enquiry"><div class="admin-enquiry-top"><div><h3>${esc(o.customer_name)} <span class="admin-status ${o.status==="Pending"?"pending":o.status==="Cancelled"?"cancelled":""}">${esc(o.status)}</span></h3><small>${esc(o.id)} · ${dateText(o.created_at)}</small></div><a class="admin-small-button" href="tel:${esc(o.phone.replace(/[^+\\d]/g,""))}">${esc(o.phone)} · Call</a></div>
      <div class="admin-customer-details"><span><small>ACCOUNT EMAIL</small><strong>${esc(o.customer_email||"—")}</strong></span><span><small>PHONE</small><strong>${esc(o.phone||"—")}</strong></span><span><small>DELIVERY / PROJECT LOCATION</small><strong>${esc(o.delivery_location||"—")}</strong></span></div>
      <div class="admin-enquiry-items">${o.items.map(i=>`<span>${esc(i.product_name)} <b>× ${i.quantity}</b></span>`).join("")}</div>
      ${o.message?`<p class="admin-enquiry-message">“${esc(o.message)}”</p>`:""}
      ${o.has_voice_note?`<div class="admin-enquiry-voice"><small>CUSTOMER VOICE NOTE</small><audio controls preload="none" src="/api/admin/enquiries/${encodeURIComponent(o.id)}/audio">Your browser cannot play this audio.</audio></div>`:""}
      <div class="admin-enquiry-actions"><div class="admin-enquiry-status-control"><small>UPDATE ORDER STATUS</small><div class="admin-status-buttons">${statusActions(o)}</div></div>${o.stock_deducted?'<span class="admin-form-note">Stock deducted. Cancelling restores it once.</span>':""}</div></article>`).join(""):'<div class="admin-empty-state">No customer enquiries yet. New requests appear here.</div>'}`;
    }else if(state.page==="inventory"){
      const rows=await api("/api/admin/inventory");
      view.innerHTML=`${pageHead("Stock history","Opening amounts, manual changes and confirmed customer requests are recorded here.")}
      ${rows.length?table(rows,[["Product","product_name"],["Change","delta"],["Balance after","quantity_after"],["Reason","reason"],["By","actor"],["Date","created_at"]]):'<div class="admin-empty-state">Stock activity will appear here when you add or update products.</div>'}`;
    }else if(state.page==="settings"){
      const s=await api("/api/admin/settings");
      view.innerHTML=`${pageHead("Store settings","Update how your business and product prices appear to customers.")}
      <form class="admin-form" id="settings-form"><div class="admin-form-grid">
      ${field("Business name","shop_name",s.shop_name)}${field("Phone number","phone",s.phone,"tel")}
      ${field("Second phone number","phone2",s.phone2,"tel")}${field("WhatsApp number","whatsapp",s.whatsapp,"tel")}<label class="admin-form-field">Show prices to customers<select name="show_prices"><option value="0" ${s.show_prices==="0"?"selected":""}>No, ask customers to enquire</option><option value="1" ${s.show_prices==="1"?"selected":""}>Yes, display product prices</option></select></label>
      ${field("Business address","address",s.address,"text",true)}${field("Google Maps link","maps_url",s.maps_url,"url",true)}
      <label class="admin-form-field full">About the business<textarea name="about" maxlength="1200">${esc(s.about||"")}</textarea></label>
      <div class="admin-settings-block full"><div><h2>Customer website sections</h2><p>Hide sections you don’t need. The product catalogue stays available.</p></div><div class="admin-visibility-grid">
      ${checkField("show_announcement","Announcement bar",s.show_announcement)}${checkField("show_hero","Main welcome section",s.show_hero)}${checkField("show_trust","Shop highlights",s.show_trust)}${checkField("show_feature","Materials feature section",s.show_feature)}${checkField("show_about","About the shop",s.show_about)}${checkField("show_contact","Contact section",s.show_contact)}${checkField("show_footer","Footer",s.show_footer)}${checkField("enable_animations","Website animations",s.enable_animations,"Use subtle entrance and motion effects")}</div></div>
      <div class="admin-settings-block full"><div><h2>Customer website color palette</h2><p>Pick colors or choose a preset. Changes go live when you save store details.</p></div>
      <div class="admin-palette-presets"><button type="button" data-palette="forest">Forest & gold</button><button type="button" data-palette="walnut">Warm walnut</button><button type="button" data-palette="charcoal">Modern charcoal</button></div>
      <div class="admin-color-grid">${colorField("theme_pine_dark","Primary dark",s.theme_pine_dark)}${colorField("theme_pine","Secondary green",s.theme_pine)}${colorField("theme_gold","Gold accent",s.theme_gold)}${colorField("theme_wood","Wood accent",s.theme_wood)}${colorField("theme_paper","Page background",s.theme_paper)}${colorField("theme_ink","Main text",s.theme_ink)}</div>
      <div class="admin-palette-preview" id="palette-preview" aria-label="Color palette preview"></div></div>
      </div><div class="admin-form-actions"><button class="button button-dark" type="submit">Save store details</button></div></form>
      <div class="admin-section-heading"><h2>Change admin access code</h2></div><form class="admin-form" id="access-code-form"><div class="admin-form-grid"><label class="admin-form-field">Current code<input type="password" name="current_code" required></label><label class="admin-form-field">New code<input type="password" name="new_code" minlength="8" required><small>At least 8 characters.</small></label></div><div class="admin-form-actions"><button class="button button-soft" type="submit">Update access code</button></div></form>
      <div class="admin-section-heading"><h2>Admin session</h2><button class="admin-small-button danger" data-logout type="button">Sign out</button></div>`;
      bindPaletteControls();
    }
  }catch(e){view.innerHTML=`<div class="admin-error">${esc(e.message)}</div><button class="button button-soft" data-reload>Reload</button>`;}
}
function productForm(p,cats){
  const edit=!!p;
  return `${pageHead(edit?"Edit product":"Add a product","Give customers the details they need to choose with confidence.")}
  <form class="admin-form" id="product-form" data-id="${edit?esc(p.id):""}"><div class="admin-form-grid">
  ${field("Product name","name",p?.name||"")}
  <label class="admin-form-field">Category<select name="category_id"><option value="">Choose a category</option>${cats.map(c=>`<option value="${c.id}" ${String(c.id)===String(p?.category_id)?"selected":""}>${esc(c.name)}</option>`).join("")}</select></label>
  ${field("Brand / manufacturer","brand",p?.brand||"")}${field("Thickness","thickness",p?.thickness||"")}${field("Board size / dimensions","dimensions",p?.dimensions||"")}${field("Price (optional)","price",p?.price??"","number")}
  <label class="admin-form-field">Available stock<input name="stock" type="number" min="0" step="1" value="${p?.stock??0}" required><small>Customers see availability, never this number.</small></label>
  <div class="admin-form-field">Product visibility<div class="admin-check-row"><label><input type="checkbox" name="active" ${p?.active!==false?"checked":""}> Active in catalogue</label><label><input type="checkbox" name="featured" ${p?.featured?"checked":""}> Featured</label></div></div>
  <label class="admin-form-field full">Description<textarea name="description" maxlength="3000">${esc(p?.description||"")}</textarea></label>
  <label class="admin-form-field full">Specifications<textarea name="specifications" maxlength="2000">${esc(p?.specifications||"")}</textarea></label>
  <div class="admin-form-field full"><label class="admin-upload" for="product-images">＋ Add product photos<small>Up to 8 JPEG, PNG or WebP images · 5 MB each</small><input id="product-images" type="file" accept="image/jpeg,image/png,image/webp" multiple></label>
    <div class="admin-previews" id="product-previews">${(p?.images||[]).map(src=>`<img src="${esc(src)}" alt="Current product photo">`).join("")}</div>
    ${edit?'<label class="admin-clear-images"><input type="checkbox" name="clear_images"> Remove all current photos</label>':""}</div>
  </div><div class="admin-form-actions"><button class="button button-dark" type="submit">${edit?"Save product":"Add product"}</button><button class="button button-soft" type="button" data-cancel-edit>Cancel</button></div></form>`;
}
function categoryForm(c){
  return `${pageHead(c?"Edit category":"Add a category","Help customers browse similar boards together.")}
  <form class="admin-form" id="category-form" data-id="${c?.id??""}"><div class="admin-form-grid">
  ${field("Category name","name",c?.name||"")}
  <label class="admin-form-field full">Description<textarea name="description" maxlength="800">${esc(c?.description||"")}</textarea></label>
  <div class="admin-form-field full"><label class="admin-upload" for="category-image">＋ Add category image<small>Optional · JPEG, PNG or WebP · up to 5 MB</small><input id="category-image" type="file" accept="image/jpeg,image/png,image/webp"></label><div class="admin-previews" id="category-previews">${c?.image?`<img src="${esc(c.image)}" alt="Current category photo">`:""}</div></div></div>
  <div class="admin-form-actions"><button class="button button-dark" type="submit">Save category</button><button class="button button-soft" type="button" data-cancel-edit>Cancel</button></div></form>`;
}
function readFile(file){
  return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error("Could not read the selected image."));reader.readAsDataURL(file);});
}
function bindPreviews(){
  const product=$("#product-images");
  if(product)product.addEventListener("change",async()=>{
    try{$("#product-previews").innerHTML=(await Promise.all([...product.files].slice(0,8).map(readFile))).map(src=>`<img src="${src}" alt="Selected product photo">`).join("");}
    catch(e){notify(e.message);}
  });
  const category=$("#category-image");
  if(category)category.addEventListener("change",async()=>{
    try{const f=category.files[0];$("#category-previews").innerHTML=f?`<img src="${await readFile(f)}" alt="Selected category photo">`:"";}
    catch(e){notify(e.message);}
  });
}
function selectPage(page){state.page=page;state.edit=null;renderWorkspace();}

app.addEventListener("click",async event=>{
  const button=event.target.closest("button,a");if(!button)return;
  try{
    if(button.hasAttribute("data-retry"))return start();
    if(button.dataset.page)return selectPage(button.dataset.page);
    if(button.hasAttribute("data-new-product")){state.edit={type:"product"};return renderPage();}
    if(button.hasAttribute("data-new-category")){state.edit={type:"category"};return renderPage();}
    if(button.dataset.editProduct){state.edit={type:"product",id:button.dataset.editProduct};return renderPage();}
    if(button.dataset.editCategory){state.edit={type:"category",id:button.dataset.editCategory};return renderPage();}
    if(button.hasAttribute("data-cancel-edit")){state.edit=null;return renderPage();}
    if(button.dataset.deleteProduct){
      if(!confirm("Delete this product? Products in customer enquiries must be deactivated to keep order history."))return;
      await api("/api/admin/products/"+encodeURIComponent(button.dataset.deleteProduct),"DELETE");notify("Product deleted.");return renderPage();
    }
    if(button.dataset.deleteCategory){
      if(!confirm("Delete this category? Its products will remain in the catalogue without a category."))return;
      await api("/api/admin/categories/"+button.dataset.deleteCategory,"DELETE");notify("Category deleted.");return renderPage();
    }
    if(button.dataset.statusChoice){
      const id=button.dataset.enquiryId,status=button.dataset.statusChoice;button.disabled=true;
      try{await api("/api/admin/enquiries/"+encodeURIComponent(id),"PUT",{status});notify("Enquiry marked "+status.toLowerCase()+".");return renderPage();}
      catch(error){button.disabled=false;throw error;}
    }
    if(button.hasAttribute("data-logout")){
      await api("/api/logout","POST",{});state.admin=null;state.edit=null;return renderGate();
    }
    if(button.hasAttribute("data-reload"))return renderPage();
  }catch(e){notify(e.message);}
});
app.addEventListener("input",event=>{
  if(event.target.id==="product-search"){
    const q=event.target.value.toLowerCase();$$("[data-product-row]",app).forEach(row=>row.classList.toggle("hidden",!row.dataset.productRow.includes(q)));
  }
});
app.addEventListener("submit",async event=>{
  event.preventDefault();const form=event.target,submit=$('button[type="submit"]',form);if(submit)submit.disabled=true;
  try{
    if(form.id==="gate-form"){
      const data=Object.fromEntries(new FormData(form));
      const result=await api("/api/admin/code-login","POST",data);
      state.admin=result.admin;state.page="dashboard";notify("Admin access granted.");return renderWorkspace();
    }
    if(form.id==="product-form"){
      const fd=new FormData(form),data={};
      ["name","category_id","brand","thickness","dimensions","price","stock","description","specifications"].forEach(k=>data[k]=fd.get(k));
      data.active=fd.has("active");data.featured=fd.has("featured");
      const files=[...($("#product-images")?.files||[])].slice(0,8);
      if(files.length)data.images=await Promise.all(files.map(readFile));else if(fd.has("clear_images"))data.images=[];
      const id=form.dataset.id;
      await api(id?"/api/admin/products/"+encodeURIComponent(id):"/api/admin/products",id?"PUT":"POST",data);
      state.edit=null;notify(id?"Product updated.":"Product added.");return renderPage();
    }
    if(form.id==="category-form"){
      const fd=new FormData(form),data={name:fd.get("name"),description:fd.get("description")};
      const file=$("#category-image")?.files[0];if(file)data.image_data=await readFile(file);
      const id=form.dataset.id;
      await api(id?"/api/admin/categories/"+id:"/api/admin/categories",id?"PUT":"POST",data);
      state.edit=null;notify(id?"Category updated.":"Category added.");return renderPage();
    }
    if(form.id==="settings-form"){
      const fd=new FormData(form),data=Object.fromEntries(fd.entries());data.show_prices=data.show_prices==="1";
      ["show_announcement","show_hero","show_trust","show_feature","show_about","show_contact","show_footer","enable_animations"].forEach(key=>data[key]=form.elements[key].checked);
      await api("/api/admin/settings","POST",data);notify("Store details saved.");return renderPage();
    }
    if(form.id==="access-code-form"){
      await api("/api/admin/access-code","POST",Object.fromEntries(new FormData(form)));
      state.admin=null;notify("Access code updated. Sign in with the new code.");return renderGate();
    }
  }catch(e){notify(e.message);if(submit)submit.disabled=false;}
});
start();
