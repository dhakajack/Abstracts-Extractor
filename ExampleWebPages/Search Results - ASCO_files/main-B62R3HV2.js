import{a as Me,b as mi,c as ui,d as hi,e as fi,f as gi,g as yi,h as Ci,i as Si,j as st,k as at,l as ct,m as vi,n as Ii,o as bi,p as Ai,q as Ei,r as Ti}from"./chunk-UGZFZ5AT.js";import"./chunk-KV6X22RI.js";import{b as _}from"./chunk-66V5A7WW.js";import{a as xe,b as ci,c as li,d as pi,e as di,f as Ie}from"./chunk-ITQD2GHH.js";import{c as Zn,d as Xn,e as ei}from"./chunk-AJQ7FX4Q.js";import{a as Jn}from"./chunk-6KXVIYK7.js";import{a as ot,b as nt,c as it,f as rt}from"./chunk-JHED3SN2.js";import{c as tt,d as ve}from"./chunk-PRMCNXBB.js";import{a as Fe,b as Gt,c as ti,d as oi,e as si,f as ai,g as me}from"./chunk-53M3DH4W.js";import{a as ni,b as ii,c as ri}from"./chunk-WM6ADIOO.js";import"./chunk-BMPVC2L3.js";import{D as Hn,J as et,K as ae,L as Vn,M as Yn,N as Kn,ba as Wn,s as qn,t as Qn,u as zn}from"./chunk-N7BYF7NO.js";import"./chunk-TLX2X25R.js";import"./chunk-DUKSTT3K.js";import"./chunk-35DUITU5.js";import"./chunk-77F5AYJ5.js";import{$ as P,$a as se,Ac as Ze,B as $o,Bc as Xe,C as qo,Ca as Ut,Cc as Bn,Dc as Ln,E as Ot,Ea as q,Ec as Un,F as Qo,Fa as ln,Fc as jn,G as zo,Gc as Gn,H as Ho,Ha as Q,Hc as $n,K as Vo,L as Yo,M as Ko,Ma as pn,N as Ve,Na as dn,O as Pt,Oa as We,P as Dt,Pa as Re,Q as Ye,Qa as mn,R as Wo,Ra as un,S as Jo,Sa as j,T as Zo,Ta as z,U as Bt,Ua as H,V as Xo,Va as Ce,W as en,X as M,Xa as hn,Y as X,Ya as fn,Z as re,Za as gn,Zb as Je,_ as tn,_a as yn,aa as on,ab as Cn,ba as Ke,bb as Sn,ca as nn,cb as vn,da as rn,db as In,eb as bn,fb as An,fc as V,ga as D,gb as En,hc as jt,ja as sn,ka as B,kb as Tn,kc as Nn,la as L,lc as Rn,ma as U,mc as Fn,n as pe,na as k,nc as xn,oa as ye,oc as Mn,pa as an,pc as _n,q as Lo,qa as Lt,qc as wn,r as Uo,ra as de,rc as F,s as kt,sc as kn,t as He,u as jo,uc as On,v as Go,vc as Se,xc as Pn,ya as cn,yc as Dn}from"./chunk-UMYD6W3Z.js";import"./chunk-4Y3FPIGA.js";import"./chunk-IBU7363M.js";import{A as C,B as fo,Bb as Fo,Bc as Oo,C as oe,Cc as ze,Db as Qe,Eb as xo,Ha as je,Hb as Mo,Ia as Ge,J as At,K as x,Ka as $e,Kb as _o,M as w,N as De,O as go,Oa as Ao,Q as yo,Qb as J,Qc as Po,U as Et,Va as Eo,Wb as Nt,_b as wo,_c as wt,a as co,ab as le,bb as To,bc as Rt,bd as Do,ca as Co,cc as Ft,da as So,e as te,fa as vo,fb as No,ga as he,gc as fe,ha as T,ia as Be,ic as ge,j as lo,k as po,ka as Tt,l as bt,ma as Le,nc as Ne,oa as Io,oc as xt,pc as Mt,pd as Bo,qc as ne,ra as h,rc as _t,s as mo,sc as ko,tc as ie,u as b,ua as Z,va as O,vb as Ro,wa as s,xa as Ue,xb as qe,y as uo,z as ho,za as bo}from"./chunk-PSWV4LLX.js";import{a as I,b as K,h as $}from"./chunk-WWX6BADO.js";function Tr(o,e){o&1&&(_t(0,"div",0)(1,"div",1),ie(2,"div",2),_t(3,"div",3),Po(4,"Loading..."),ko()()())}var $t=(()=>{let e=class e{constructor(){this.oktaStateService=s(Yn),this.oktaFacade=s(F),this.breakpointObserver=s(On),this.aceService=s(_),this.store=s(M),this.environment=s(D),this.isLoading=Bo(()=>this.aceService.isRedirecting()),xo(()=>{this.authStateObs=this.oktaStateService.authState$.pipe(T(t=>{let n={authState:t};return this.oktaFacade.init(n),b(t)})),this.authStateObs.subscribe(t=>{this.environment.production||console.log("isAuthenticated",t.isAuthenticated)}),this.breakpointStateObs=this.breakpointObserver.observe([Se.XSmall,Se.Small,Se.Medium,Se.Large,Se.XLarge]).pipe(T(t=>(this.store.dispatch(kn(t)),b(t)))),this.breakpointStateObs.subscribe(t=>{if(!this.environment.production){let n=t?.breakpoints,r=Object.keys(n).filter(a=>n[a])[0];console.log(r)}})})}};e.\u0275fac=function(n){return new(n||e)},e.\u0275cmp=J({type:e,selectors:[["ace-authentication"]],decls:1,vars:1,consts:[[1,"full-screen-loader"],[1,"loader-content"],[1,"spinner"],[1,"loading-text"]],template:function(n,r){n&1&&fe(0,Tr,5,0,"div",0),n&2&&ge(r.isLoading()?0:-1)},styles:[".full-screen-loader[_ngcontent-%COMP%]{position:fixed;top:0;left:0;width:100vw;height:100vh;background-color:#fff;display:flex;justify-content:center;align-items:center;z-index:9999;flex-direction:column}.loader-content[_ngcontent-%COMP%]{text-align:center}.loading-text[_ngcontent-%COMP%]{font-size:1.5rem;color:#555;margin-top:16px;font-weight:600}.spinner[_ngcontent-%COMP%]{border:4px solid #e0e0e0;border-top:4px solid #3f51b5;border-radius:50%;width:48px;height:48px;animation:_ngcontent-%COMP%_spin 1s linear infinite;margin:0 auto}@keyframes _ngcontent-%COMP%_spin{0%{transform:rotate(0)}to{transform:rotate(360deg)}}"],changeDetection:0});let o=e;return o})();var be=Ve("[CmsNavigation Page] Init"),lt=Ve("[CmsNavigation/API] Load CmsNavigation Success",Pt()),pt=Ve("[CmsNavigation/API] Load CmsNavigation Failure",Pt());var Ni="cmsNavigation",dt=Fn({selectId:o=>o.entryType}),Nr=dt.getInitialState({loaded:!1,error:null}),Rr=nn(Nr,Ke(be,o=>K(I({},o),{loaded:!1})),Ke(lt,(o,{cmsNavigation:e})=>dt.upsertOne(e,K(I({},o),{loaded:!0}))),Ke(pt,(o,{error:e})=>K(I({},o),{error:e})));function Ri(o,e){return Rr(o,e)}var _e=tn(Ni),{selectAll:Fr,selectEntities:xr}=dt.getSelectors(),Fi=re(_e,o=>o.loaded),Os=re(_e,o=>o.error),xi=re(_e,o=>Fr(o)),Mi=re(_e,o=>o?xr(o):null),Mr=re(_e,o=>o.selectedId),_i=re(Mi,Mr,(o,e)=>e?o[e]:void 0),wi=re(Mi,o=>o[tt.NAVIGATION_AND_FOOTER]);var mt=(()=>{let e=class e{constructor(){this.store=s(M),this.loaded$=this.store.pipe(X(Fi)),this.allCmsNavigation$=this.store.pipe(X(xi)),this.selectedCmsNavigation$=this.store.pipe(X(_i)),this.cmsNavigationSignal=this.store.selectSignal(wi)}init(){this.store.dispatch(be())}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})();var we=(()=>{let e=class e{constructor(){this.document=s(Ge),this.platformId=s(le),this.documentIsAccessible=pe(this.platformId)}static getCookieRegExp(t){let n=t.replace(/([[\]{}()|=;+?,.*^$\\])/gi,"\\$1");return new RegExp("(?:^"+n+"|;\\s*"+n+")=(.*?)(?:;|$)","g")}static safeDecodeURIComponent(t){try{return decodeURIComponent(t)}catch{return t}}check(t){return this.documentIsAccessible?(t=encodeURIComponent(t),e.getCookieRegExp(t).test(this.document.cookie)):!1}get(t){if(this.check(t)){t=encodeURIComponent(t);let r=e.getCookieRegExp(t).exec(this.document.cookie);return r?.[1]?e.safeDecodeURIComponent(r[1]):""}else return""}getAll(){if(!this.documentIsAccessible)return{};let t={},n=this.document;return n.cookie&&n.cookie!==""&&n.cookie.split(";").forEach(r=>{let[a,l]=r.split("=");t[e.safeDecodeURIComponent(a.replace(/^ /,""))]=e.safeDecodeURIComponent(l)}),t}set(t,n,r,a,l,m,p,u){if(!this.documentIsAccessible)return;if(typeof r=="number"||r instanceof Date||a||l||m||p){let S={expires:r,path:a,domain:l,secure:m,sameSite:p||"Lax",partitioned:u};this.set(t,n,S);return}let c=encodeURIComponent(t)+"="+encodeURIComponent(n)+";",d=r||{};if(d.expires)if(typeof d.expires=="number"){let S=new Date(new Date().getTime()+d.expires*1e3*60*60*24);c+="expires="+S.toUTCString()+";"}else c+="expires="+d.expires.toUTCString()+";";d.path&&(c+="path="+d.path+";"),d.domain&&(c+="domain="+d.domain+";"),d.secure===!1&&d.sameSite==="None"&&(d.secure=!0,console.warn(`[ngx-cookie-service] Cookie ${t} was forced with secure flag because sameSite=None.More details : https://github.com/stevermeister/ngx-cookie-service/issues/86#issuecomment-597720130`)),d.secure&&(c+="secure;"),d.sameSite||(d.sameSite="Lax"),c+="sameSite="+d.sameSite+";",d.partitioned&&(c+="Partitioned;"),this.document.cookie=c}delete(t,n,r,a,l="Lax"){if(!this.documentIsAccessible)return;let m=new Date("Thu, 01 Jan 1970 00:00:01 GMT");this.set(t,"",{expires:m,path:n,domain:r,secure:a,sameSite:l})}deleteAll(t,n,r,a="Lax"){if(!this.documentIsAccessible)return;let l=this.getAll();for(let m in l)l.hasOwnProperty(m)&&this.delete(m,t,n,r,a)}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac,providedIn:"root"});let o=e;return o})();var ki=(()=>{let e=class e{constructor(){this.cmsContentFacade=s(me),this.getCMSBreadcrumb=()=>$(this,null,function*(){let n=(yield uo(this.cmsContentFacade.selectedCmsContentEntity$))?.type;return n==="CMSBranchPage"?{breadcrumb:this.cmsContentFacade.selectedBranchPageSignal()?.relatedConference?.breadcrumb||"",contentKey:n}:n==="CMSBasicPage"?{breadcrumb:this.cmsContentFacade.selectedBasicPageSignal()?.relatedConference?.breadcrumb||"",contentKey:n}:n==="CMSConferencePage"?{breadcrumb:this.cmsContentFacade.selectCMSConferencePageSignal()?.breadcrumb||"",contentKey:n}:null})}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac,providedIn:"root"});let o=e;return o})();var wr=()=>[import("./chunk-WTXDLHHN.js").then(o=>o.AuthenticationMenuComponent)],kr=()=>[$t];function Or(o,e){o&1&&ne(0,"ace-authentication")(1,"router-outlet")}function Pr(o,e){if(o&1&&ne(0,"design-system-emergency-alert-banner",0),o&2){let i=ze(2);Ne("alertBannerData",i.alertBannerStore==null?null:i.alertBannerStore.alertBanner())}}function Dr(o,e){if(o&1&&ne(0,"design-system-advertising",1),o&2){let i=ze(2);Ne("adCode",i.advertisingService.adCode())}}function Br(o,e){o&1&&ne(0,"ace-authentication-menu")}function Lr(o,e){o&1&&ne(0,"ace-authentication")}function Ur(o,e){if(o&1&&(fe(0,Pr,1,1,"design-system-emergency-alert-banner",0),fe(1,Dr,1,1,"design-system-advertising",1),xt(2,"design-system-global-header",2),Nt(3,Br,1,0),Rt(4,3,wr),Ft(),Mt(),ne(6,"router-outlet"),xt(7,"div",3),ne(8,"design-system-footer",4),Mt(),Nt(9,Lr,1,0),Rt(10,9,kr),Ft()),o&2){let i,t=ze();ge(t.alertBannerStore!=null&&t.alertBannerStore.alertBanner()&&(!(t.alertBannerStore==null||(i=t.alertBannerStore.alertBanner())==null)&&i.message)?0:-1),qe(),ge(t.advertisingService.adConfig().enabled?1:-1),qe(),Ne("logoDesktop",wt(t.logoDesktop))("logoMobile",wt(t.logoMobile))("searchButton",t.searchButton)("signInButton",t.signInButton)("cmsNavigationSignal",t.cmsNavigationSignal())("cmsConferenceSignal",t.cmsConferenceSignal())("cmsBranchSignal",t.cmsBranchSignal())("cmsBasicSignal",t.cmsBasicSignal()),qe(6),Ne("cmsNavigationSignal",t.cmsNavigationSignal())("copyright",t.footerCopyright)}}var Oi=(()=>{let e=class e{handleCookieEvent(){this.oneTrustCookieAndDatadog()}constructor(){this.MultiSearchBarSize=cn,this.cmsNavFacade=s(mt),this.aceService=s(_),this.pageTitleService=s(Jn),this.store=s(M),this.router=s(Ho),this.cmsContentFacade=s(me),this.cookieService=s(we),this.activatedRoute=s(Qo),this.conferenceDataService=s(ki),this.environment=s(D),this.searchButton=Zn,this.signInButton=Xn,this.cmsNavigationSignal=this.cmsNavFacade.cmsNavigationSignal,this.cmsConferenceSignal=this.cmsContentFacade.selectCMSConferencePageSignal,this.cmsBasicSignal=this.cmsContentFacade.selectedBasicPageSignal,this.cmsBranchSignal=this.cmsContentFacade.selectedBranchPageSignal,this.headerDesktopLogo=null,this.headerMobileLogo=null,this.previousUrl=null,this.previousTitle=null,this.advertisingService=s(Nn),this.subscription=new co,this.alertBannerStore=s(jt),this.oneTrustPreferenceCookieValue=[],this.previousMediaType="",this.cookieName="oneTrustPreferenceData",this.cmsNavFacade.init(),this.isUserLoggedIn$=this.store.select(_n),this.accessToken$=this.store.select(wn),this.environment.production||console.log("environment",this.environment),this.headerLogoAndCopyrightSubscription=this.aceService.subscribeLogoAndCopyright().subscribe(t=>{this.headerDesktopLogo=t.desktopLogo,this.headerMobileLogo=t.mobileLogo,this.footerCopyright=t.footerCopyright,this.updateLogoAndCopyright()}),this.updateLogoAndCopyright()}updateLogoAndCopyright(){this.logoDesktop=this.headerDesktopLogo?Ut(this.headerDesktopLogo):"assets/images/asco-logo-header-desktop-580.png",this.logoMobile=this.headerMobileLogo?Ut(this.headerMobileLogo):"assets/images/asco-mobile-logo-162.png",this.footerCopyright=this.footerCopyright?this.footerCopyright:"\xA9 "+new Date().getFullYear().toString()+" "+ei}ngOnInit(){this.isUserLoggedIn$.subscribe(t=>{typeof t=="boolean"&&(this.loggedInStatus=t,fo([this.pageTitleService.currentTitle$.pipe(Et(),he("")),this.router.events.pipe(x(r=>r instanceof Ot),C(r=>r.urlAfterRedirects),he(window.location.pathname)),this.pageTitleService.currentMediaType$?.pipe(Et(),he(""))]).subscribe(([r,a,l])=>{let m=r&&r!==this.previousTitle,p=a!==this.previousUrl,u=l!==this.previousMediaType;(m||p||u)&&(this.previousTitle=r,this.previousUrl=a,this.previousMediaType=l,this.title=r,this.currentUrl=a,this.triggerAnalytics(a))}))}),this.alertBannerStore.initAlertBanner(),this.handleScrollOnRouteChange()}triggerAnalytics(t){return $(this,null,function*(){let{title:n}=this;if(n==="Page Not Found"){this.setAnalytics(n,["Page Not Found"]);return}if(n==="American Society of Clinical Oncology"){t==="/"&&this.setAnalytics(this.title,[""]);return}if(n){let r=this.aceService.getSource(),a;r==="CMS"&&(a=yield this.conferenceDataService.getCMSBreadcrumb());let l=t.split("?")[0].split("/").filter(Boolean).map(m=>this.isCmsSegment(m,a)&&a.breadcrumb?a.breadcrumb:ln(m));l.length&&l.pop(),l.push(n),this.setAnalytics(n,l),this.pageTitleService.setTitle("")}})}setAnalytics(t,n){let r=this.aceService.getAnalyticsData();n?.includes("Abstracts & Presentations")&&r?.media_type&&(n=r?.hirarchy);let a=I({pageName:r.analytics_title||t,siteName:"ASCO",hierarchy:n},this.getConditionalAnalyticsData(r));this.aceService.isEmbargoEnv()||this.store.dispatch(rn(a))}getConditionalAnalyticsData(t){let n={};return t.media_type&&(n.mediaType=t.media_type),t.abstract_id&&(n.abstract_id=t.abstract_id),t.session_id&&(n.session_id=t.session_id),t.meeting?.id&&(n.meeting=t.meeting),t.presentation_id&&(n.presentation_id=t.presentation_id),t.session_participation_id&&(n.session_participation_id=t.session_participation_id),n}oneTrustCookieAndDatadog(){this.cookieService.get(this.cookieName)&&(this.oneTrustPreferenceCookieValue=JSON.parse(this.cookieService.get(this.cookieName)),this.oneTrustPreferenceCookieValue[2]?.TransactionType===ve.DECLINE?(de.stopSessionReplayRecording(),de.setTrackingConsent("not-granted")):this.oneTrustPreferenceCookieValue[2]?.TransactionType===ve.CONFIRMED&&(de.startSessionReplayRecording(),de.setTrackingConsent("granted")))}ngOnDestroy(){this.subscription.unsubscribe(),this.headerLogoAndCopyrightSubscription&&this.headerLogoAndCopyrightSubscription.unsubscribe()}handleScrollOnRouteChange(){this.router.events.pipe(x(t=>t instanceof Ot),C(()=>{let t=this.activatedRoute;for(;t.firstChild;)t=t.firstChild;return t}),oe(t=>t.data)).subscribe(t=>{!t.disableScrollToTop&&window.scrollTo({top:0,behavior:"smooth"})})}isCmsSegment(t,n){return t.toLocaleLowerCase()===n?.contentKey?.toLocaleLowerCase()||t==="quality"}};e.\u0275fac=function(n){return new(n||e)},e.\u0275cmp=J({type:e,selectors:[["ace-root"]],hostBindings:function(n,r){n&1&&Oo("OneTrustGroupsUpdated",function(l){return r.handleCookieEvent(l)},Ro)},features:[Do([F,me,we,jt])],decls:2,vars:1,consts:[[3,"alertBannerData"],[3,"adCode"],[3,"logoDesktop","logoMobile","searchButton","signInButton","cmsNavigationSignal","cmsConferenceSignal","cmsBranchSignal","cmsBasicSignal"],[1,"container"],[3,"cmsNavigationSignal","copyright"]],template:function(n,r){n&1&&fe(0,Or,2,0)(1,Ur,12,14),n&2&&ge(r.aceService.isEmbargoEnv()&&!r.loggedInStatus?0:1)},dependencies:[Yo,zo,zn,Hn,Qn,qn,$t,Wn],encapsulation:2});let o=e;return o})();var jr="@",Gr=(()=>{class o{doc;delegate;zone;animationType;moduleImpl;_rendererFactoryPromise=null;scheduler=null;injector=s(je);loadingSchedulerFn=s($r,{optional:!0});_engine;constructor(i,t,n,r,a){this.doc=i,this.delegate=t,this.zone=n,this.animationType=r,this.moduleImpl=a}ngOnDestroy(){this._engine?.flush()}loadImpl(){let i=()=>this.moduleImpl??import("./chunk-F4F2AREE.js").then(n=>n),t;return this.loadingSchedulerFn?t=this.loadingSchedulerFn(i):t=i(),t.catch(n=>{throw new Io(5300,!1)}).then(({\u0275createEngine:n,\u0275AnimationRendererFactory:r})=>{this._engine=n(this.animationType,this.doc);let a=new r(this.delegate,this._engine,this.zone);return this.delegate=a,a})}createRenderer(i,t){let n=this.delegate.createRenderer(i,t);if(n.\u0275type===0)return n;typeof n.throwOnSyntheticProps=="boolean"&&(n.throwOnSyntheticProps=!1);let r=new Qt(n);return t?.data?.animation&&!this._rendererFactoryPromise&&(this._rendererFactoryPromise=this.loadImpl()),this._rendererFactoryPromise?.then(a=>{let l=a.createRenderer(i,t);r.use(l),this.scheduler??=this.injector.get(Ao,null,{optional:!0}),this.scheduler?.notify(10)}).catch(a=>{r.use(n)}),r}begin(){this.delegate.begin?.()}end(){this.delegate.end?.()}whenRenderingDone(){return this.delegate.whenRenderingDone?.()??Promise.resolve()}componentReplaced(i){this._engine?.flush(),this.delegate.componentReplaced?.(i)}static \u0275fac=function(t){_o()};static \u0275prov=h({token:o,factory:o.\u0275fac})}return o})(),Qt=class{delegate;replay=[];\u0275type=1;constructor(e){this.delegate=e}use(e){if(this.delegate=e,this.replay!==null){for(let i of this.replay)i(e);this.replay=null}}get data(){return this.delegate.data}destroy(){this.replay=null,this.delegate.destroy()}createElement(e,i){return this.delegate.createElement(e,i)}createComment(e){return this.delegate.createComment(e)}createText(e){return this.delegate.createText(e)}get destroyNode(){return this.delegate.destroyNode}appendChild(e,i){this.delegate.appendChild(e,i)}insertBefore(e,i,t,n){this.delegate.insertBefore(e,i,t,n)}removeChild(e,i,t,n){this.delegate.removeChild(e,i,t,n)}selectRootElement(e,i){return this.delegate.selectRootElement(e,i)}parentNode(e){return this.delegate.parentNode(e)}nextSibling(e){return this.delegate.nextSibling(e)}setAttribute(e,i,t,n){this.delegate.setAttribute(e,i,t,n)}removeAttribute(e,i,t){this.delegate.removeAttribute(e,i,t)}addClass(e,i){this.delegate.addClass(e,i)}removeClass(e,i){this.delegate.removeClass(e,i)}setStyle(e,i,t,n){this.delegate.setStyle(e,i,t,n)}removeStyle(e,i,t){this.delegate.removeStyle(e,i,t)}setProperty(e,i,t){this.shouldReplay(i)&&this.replay.push(n=>n.setProperty(e,i,t)),this.delegate.setProperty(e,i,t)}setValue(e,i){this.delegate.setValue(e,i)}listen(e,i,t,n){return this.shouldReplay(i)&&this.replay.push(r=>r.listen(e,i,t,n)),this.delegate.listen(e,i,t,n)}shouldReplay(e){return this.replay!==null&&e.startsWith(jr)}},$r=new Z("");function Pi(o="animations"){return Fo("NgAsyncAnimations"),Ue([{provide:Mo,useFactory:(e,i,t)=>new Gr(e,i,t,o),deps:[Ge,Lo,Qe]},{provide:To,useValue:o==="noop"?"NoopAnimations":"BrowserAnimations"}])}var qr=(o,e,i)=>{let t=["POST","PUT","PATCH"].indexOf(o.method.toUpperCase())!==-1,n=p=>["variables","extensions"].indexOf(p.toLowerCase())!==-1,r=o.body.length,a=o.options&&o.options.useMultipart,l;if(a){if(r)return new te(p=>p.error(new Error("File upload is not available when combined with Batching")));if(!t)return new te(p=>p.error(new Error("File upload is not available when GET is used")));if(!i)return new te(p=>p.error(new Error(`To use File upload you need to pass "extractFiles" function from "extract-files" library to HttpLink's options`)));l=i(o.body),a=!!l.files.size}let m={};if(r){if(!t)return new te(p=>p.error(new Error("Batching is not available for GET requests")));m={body:o.body}}else{let p=a?l.clone:o.body;t?m={body:p}:m={params:Object.keys(o.body).reduce((c,d)=>{let S=o.body[d];return c[d]=n(d)?JSON.stringify(S):S,c},{})}}if(a&&t){let p=new FormData;p.append("operations",JSON.stringify(m.body));let u={},c=l.files,d=0;c.forEach(S=>{u[++d]=S}),p.append("map",JSON.stringify(u)),d=0,c.forEach((S,f)=>{p.append(++d+"",f,f.name)}),m.body=p}return e.request(o.method,o.url,I(I({observe:"response",responseType:"json",reportProgress:!1},m),o.options))},Qr=(o,e)=>o&&e?e.keys().reduce((t,n)=>t.set(n,e.getAll(n)),o):e||o;function zr(...o){return o.find(e=>typeof e<"u")}function Hr(o){let e=o.headers&&o.headers instanceof kt?o.headers:new kt(o.headers);if(o.clientAwareness){let{name:i,version:t}=o.clientAwareness;i&&!e.has("apollographql-client-name")&&(e=e.set("apollographql-client-name",i)),t&&!e.has("apollographql-client-version")&&(e=e.set("apollographql-client-version",t))}return e}var Vr={batchInterval:10,batchMax:10,uri:"graphql",method:"POST",withCredentials:!1,includeQuery:!0,includeExtensions:!1,useMultipart:!1};function Ae(o,e,i){return zr(o[i],e[i],Vr[i])}var zt=class extends Re{httpClient;options;requester;print=dn;constructor(e,i){super(),this.httpClient=e,this.options=i,this.options.operationPrinter&&(this.print=this.options.operationPrinter),this.requester=t=>new We(n=>{let r=t.getContext(),a=Ae(r,this.options,"method"),l=Ae(r,this.options,"includeQuery"),m=Ae(r,this.options,"includeExtensions"),p=Ae(r,this.options,"uri"),u=Ae(r,this.options,"withCredentials"),c=Ae(r,this.options,"useMultipart"),d=this.options.useGETForQueries===!0,S=t.query.definitions.some(E=>E.kind==="OperationDefinition"&&E.operation==="query");d&&S&&(a="GET");let f={method:a,url:typeof p=="function"?p(t):p,body:{operationName:t.operationName,variables:t.variables},options:{withCredentials:u,useMultipart:c,headers:this.options.headers}};m&&(f.body.extensions=t.extensions),l&&(f.body.query=this.print(t.query));let g=Hr(r);f.options.headers=Qr(f.options.headers,g);let G=qr(f,this.httpClient,this.options.extractFiles).subscribe({next:E=>{t.setContext({response:E}),n.next(E.body)},error:E=>n.error(E),complete:()=>n.complete()});return()=>{G.closed||G.unsubscribe()}})}request(e){return this.requester(e)}},Di=(()=>{class o{httpClient;constructor(i){this.httpClient=i}create(i){return new zt(this.httpClient,i)}static \u0275fac=function(t){return new(t||o)(O(He))};static \u0275prov=h({token:o,factory:o.\u0275fac,providedIn:"root"})}return o})();var R={production:!1,api:{cacheKey:"home",name:"dev",region:"us-east-1",uri:"https://dev-api.asco.org/graphql",key:"da2-klket3iwava2bh7r3e3oprrv5u"},datadog_rum:{beta_config:{beta_enable:!1,applicationId:"",clientToken:"",env:"dev",service:"dev-home-beta",version:"1.0"},live_config:{live_enable:!0,applicationId:"20c9b168-3620-4b1b-8075-d19600ca2502",clientToken:"pub6c5435816497452b366dd5690ae581a9",env:"dev",service:"dev-home-live",version:"1.0"}},api2:{uri:"https://dev-api.asco.org/graphql2",authorization:"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJwdWJsaWN0b2tlbiIsIm5hbWUiOiJQdWJsaWNBY2Nlc3MiLCJzY29wZSI6ImFwaS5hc2NvLm9yZy9ncmFwaHFsLnB1YmxpYyIsImNsaWVudF9pZCI6InB1YmxpYyIsImlhdCI6MTc0MDYxMDg4MH0.IDpjsDUWSbUr66EnCtFb_-0ezKqkmd9PPSlmpb-GIYI"},settings:{dataExpiration:600,notesPageSize:6,sessionsPageSize:5,showCollections:!1,enablePWA:!1},variables:{FQDN:"dev.home.asco.org",ENV_NAME:"HOME",SITE_NAME:"ASCO"},oktaConfig:{baseUrl:"https://stage-signin.asco.org",clientId:"0oa28ndc4yz9gofn70h8",issuer:"https://stage-signin.asco.org/oauth2/ausjvd4yftbauKQcJ0h7",redirectUri:"http://localhost:4204/login",scopes:["openid","offline_access","email","profile"],i18n:{en:{"primaryauth.title":"Welcome Back!","errors.E0000004":"Your username and/or password were not found. Please verify your information and try again.","password.expired.title":"Your password has expired","error.expired.session":"Log-in session has expired. Please refresh your browser to continue."}}},dashboardUrl:{__typename:"Url",fqdn:"dev-dashboard.asco.org",target:"_blank"},profileUrl:{__typename:"Url",fqdn:"stage-profile2.asco.org",target:"_blank"},createAccount:{__typename:"Url",fqdn:"stage-login.asco.org",path:"/register"},forgotPassword:{__typename:"Url",fqdn:"stage-login.asco.org",path:"/reset/request"},p3sdk:{apikey:"oYQMcDhy_sV63BY8yx3skBzrpCO9iTuX"},adConfig:{scriptPath:"https://securepubads.g.doubleclick.net/tag/js/gpt.js",desktopAdSlotId:"/35215761/asco/asco.skyscraper",mobileAdSlotId:"/35215761/asco/asco.leaderboard",adTarget:"asco_zone"}};var Bi=(()=>{let e=class e{constructor(){this.configService=s(Vn),this.oktaAuth=s(ae),this.platformId=s(le),this.window=s(ye),this.environment=s(D),this.aceService=s(_),this.injector=s(je,{optional:!0})??void 0}ngOnInit(){$(this,null,function*(){let t=this.configService.getConfig();if(!t)throw new Error("Okta config is not provided");try{pe(this.platformId)&&(yield this.oktaAuth.handleLoginRedirect(),this.aceService.stopRedirect())}catch(n){let r=this.oktaAuth.idx.isInteractionRequiredError;if(r(n)&&this.injector){let{onAuthResume:a,onAuthRequired:l}=t,m=a||l;if(m){m(this.oktaAuth,this.injector);return}}n.error==="access_denied"?this.window.location.href=`${this.environment.oktaConfig.baseUrl}/error/403`:console.error(n.toString())}})}};e.\u0275fac=function(n){return new(n||e)},e.\u0275cmp=J({type:e,selectors:[["ace-callback-component"]],decls:1,vars:0,template:function(n,r){n&1&&ie(0,"div")},encapsulation:2,changeDetection:0});let o=e;return o})();function ce(o){return De(e=>{let i=o(e),t=Array.isArray(i)?i:[i];return b(e).pipe(Le(...t))})}var Li=(()=>{let e=class e extends z{constructor(){super(s(j)),this.document=H`
    ${se}
    ${hn}
    ${Cn}
    ${Sn}
    ${In}

    query getContentByUID($uid: String!) {
      getContentByUID(uid: $uid) {
        result {
          ... on AbstractContentItem {
            ...AbstractContentFields
          }
          ... on PosterContentItem {
            ...PosterContentFields
          }
          ... on PresentationContentItem {
            ...PresentationContentFields
          }
          ... on VideosSlidesContentItem {
            ...VideosSlidesContentFields
          }
        }
        status
        errors {
          ...ErrorFields
        }
      }
    }
  `}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac,providedIn:"root"});let o=e;return o})();var Ui=(()=>{let e=class e{constructor(){this.actions$=s(L),this.store=s(M),this.oktaFacade=s(F),this.getContentByUidGQL=s(Li),this.environment=s(D),this.loggingService=s(V),this.correlationId=Q(),this.watchQueryOptions=()=>({context:{graphql2:!0,headers:{"X-Correlation-ID":this.correlationId}}}),this.init$=B(()=>this.actions$.pipe(U(Me),ce(()=>this.store.select(Xe)),T(([,t])=>{let n=t.uid;return this.fetchGQLData({uid:n})}),T(t=>{if(!t||t.value.status==="ERROR"||!t.value.result)throw new Error(t?.value.errors[0]?.code||"Request not found");let n=t.value.result.__typename,r={uid:null,contentItem:{AbstractContentItem:null,JournalContentItem:null,PosterContentItem:null,VideosSlidesContentItem:null,SessionContentItem:null,PresentationContentItem:null}};return r.contentItem[n]=t.value.result,r.uid=t.value.result.uid,b(mi(r))}),w(t=>{let n=q(t);return this.loggingService.error(n,{stack:t.stack,correlationId:this.correlationId,source:"getContentByUid"}),b(ui({error:n}))}))),this.fetchGQLData=t=>this.getContentByUidGQL.watch(t,this.watchQueryOptions()).valueChanges.pipe(C(n=>({value:n.data.getContentByUID,loaded:!0})))}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})();var ji=(()=>{let e=class e extends z{constructor(){super(s(j)),this.document=H`
    ${se}
    ${Ce}

    query getRecommendationsByContentType($contentType: String!, $contentId: String!, $contentSourceId: String) {
      getRecommendationsByContentType(
        input: { contentType: $contentType, contentId: $contentId, contentSourceId: $contentSourceId }
      ) {
        status
        result {
          title
          contentId
          contentSourceId
          contentType
          contentUrl {
            ...UrlFields
          }
          journalName
          meetingName
          presentationId
          primaryPerson {
            ascoId
            displayName
            fullNameWithDesignation
            order
            organizationName
            photoUrl {
              ...UrlFields
            }
            pictureURL {
              ...UrlFields
            }
            role
          }
          publishDate {
            end
            start
            timeZone
          }
          thumbnailUrl {
            ...UrlFields
          }
        }
        errors {
          ...ErrorFields
        }
      }
    }
  `}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac,providedIn:"root"});let o=e;return o})();var ut=(()=>{let e=class e{constructor(){this.actions$=s(L),this.store=s(M),this.oktaFacade=s(F),this.getRecommendationsByContentTypeGQLService=s(ji),this.loggingService=s(V),this.correlationId=Q(),this.watchQueryOptions=()=>({context:{graphql1:!0,headers:{"X-Correlation-ID":this.correlationId}}}),this.init$=B(()=>this.actions$.pipe(U(yi),ce(()=>this.store.select(Xe)),oe(([,t])=>{let n=t.uid,{numberAsString:r,camelCaseString:a}=ii(n);return this.fetchRecommendationsByContentTypeGQLData({contentType:a,contentId:r})}),T(t=>b(Ci({recommendations:t}))),w(t=>{let n=q(t);return this.loggingService.error(n,{stack:t.stack,correlationId:this.correlationId,source:"getRecommendationsByContentType"}),b(Si({error:n}))}))),this.fetchRecommendationsByContentTypeGQLData=t=>this.getRecommendationsByContentTypeGQLService.watch(t,this.watchQueryOptions()).valueChanges.pipe(C(n=>n.data.getRecommendationsByContentType),x(n=>n.status==="SUCCESS"&&!!n.result),C(n=>({id:t.contentType,recommendations:n.result,loaded:!0})))}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})();var Gi=(()=>{let e=class e extends z{constructor(){super(s(j)),this.document=H`
    ${Ce}

    query getPresentation($presentationId: String!) {
      presentation(presentationId: $presentationId) {
        status
        result {
          __typename
          hasSlidesAccess
          hasVideosAccess
          contentId
          mediaVideos {
            m3u8 {
              ...UrlFields
              __typename
            }

            mp4 {
              ...UrlFields
              __typename
            }
            mediaDuration
            previewHiRes {
              ...UrlFields
              __typename
            }
            previewLowRes {
              ...UrlFields
              __typename
            }
            __typename
          }
          mediaSlides {
            id
            pptDeck {
              ...UrlFields
              __typename
            }
            pageTotal
            previewHiRes {
              ...UrlFields
              __typename
            }
            previewLowRes {
              ...UrlFields
              __typename
            }
            pages {
              pageNumber
              previewLowRes {
                ...UrlFields
                __typename
              }
              previewHiRes {
                ...UrlFields
                __typename
              }
              pageLowRes {
                ...UrlFields
                __typename
              }
              pageHiRes {
                ...UrlFields
                __typename
              }
              pagePpt {
                ...UrlFields
                __typename
              }
              __typename
            }
            __typename
          }
          mediaPosters {
            id
            pages {
              pageLowRes {
                ...UrlFields
                __typename
              }
              pageHiRes {
                ...UrlFields
                __typename
              }
              pagePpt {
                ...UrlFields
                __typename
              }
              previewLowRes {
                ...UrlFields
                __typename
              }
              previewHiRes {
                ...UrlFields
                __typename
              }
              pageNumber
              __typename
            }
            pageTotal
            pptDeck {
              ...UrlFields
              __typename
            }
            previewLowRes {
              ...UrlFields
              __typename
            }
            previewHiRes {
              ...UrlFields
              __typename
            }
            submitDate
            __typename
          }
          downloadAllUrl {
            ...UrlFields
            __typename
          }
          tracks {
            track
            trackId
          }
          session {
            downloadAllUrl {
              ...UrlFields
              __typename
            }
            contentId
            title
            sessionType
            sessionDates {
              start
              end
              timeZone
              __typename
            }
            __typename
          }
          meeting {
            contentId
            title
            abstractTitleReleaseDate {
              start
              end
              timeZone
            }
            productBundlePurchaseUrl {
              ...UrlFields
              __typename
            }
            meetingDates {
              start
              end
              timeZone
            }
            meetingYear
            meetingType {
              name
              active
              displayOrder
            }
          }
          abstract {
            downloadUrl {
              ...UrlFields
              __typename
            }
            subTrack {
              subTrack
              __typename
            }
            abstractErrata {
              ...UrlFields
              __typename
            }
            abstractId
            abstractNumber
            abstractPresentationMeetingDate
            abstractPresentedOutsideFlag
            abstractPresentedAtMeeting
            abstractResultsConclusions
            abstractTitle
            abstractType
            additionalFundingSource
            agreeToPresent

            fullBody
            clinicalResearchPolicyAgree
            clinicalTrialFlag
            clinicalTrialRegisteredFlag
            clinicalTrialRegistryName
            clinicalTrialRegistryNumber
            confidentialityAgree
            disclosureUrl {
              ...UrlFields
              __typename
            }
            copyrightPolicyAgree
            doi
            fundingSource
            firstAuthorMembershipInfo
            journalCitation
            lbaRelease1Flag
            lbaRelease2Flag
            lbaRelease3Flag
            originalResearchFlag
            posterBoardNumber
            priorPresentationPolicyAgree
            survey_how_found
            submittedForPubInMedJornalFlag
            researchType
            tempAbstractId
            __typename
          }
          url {
            ...UrlFields
          }
          presentation {
            presentationDates {
              start
              end
              timeZone
            }
            abstractNumber
            presentationType
            posterBoardNumber
            title
          }
        }
        __typename
      }
    }
  `}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac,providedIn:"root"});let o=e;return o})();var $i=(()=>{let e=class e{constructor(){this.actions$=s(L),this.oktaFacade=s(F),this.getPresentationByIdGQL=s(Gi),this.loggingService=s(V),this.correlationId=Q(),this.watchQueryOptions=()=>({context:{graphql1:!0,headers:{"X-Correlation-ID":this.correlationId}}}),this.init$=B(()=>this.actions$.pipe(U(vi),oe(t=>{let n=t.presentationId;return this.fetchGQLData({presentationId:n})}),T(t=>b(Ii({presentationData:t.data,id:t.id}))),w(t=>{let n=q(t);return this.loggingService.error(n,{stack:t.stack,correlationId:this.correlationId,source:"getPresentationById"}),b(bi({error:n}))}))),this.fetchGQLData=t=>this.getPresentationByIdGQL.watch(t,this.watchQueryOptions()).valueChanges.pipe(C(n=>n.data.presentation),x(n=>n.status==="SUCCESS"&&!!n.result),C(n=>({id:t.presentationId??null,data:n.result})))}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})();var qi=(()=>{let e=class e extends z{constructor(){super(s(j)),this.document=H`
    ${se}
    ${Ce}

    query getRecommendedBuckets($contentType: String!) {
      getRecommendedBuckets(input: { contentType: $contentType }) {
        result {
          prompt
          recommendations {
            title
            contentId
            contentSourceId
            contentType
            contentUrl {
              ...UrlFields
            }
            journalName
            meetingName
            presentationId
            primaryPerson {
              ascoId
              displayName
              fullNameWithDesignation
              order
              organizationName
              photoUrl {
                ...UrlFields
              }
              pictureURL {
                ...UrlFields
              }
              role
            }
            publishDate {
              end
              start
              timeZone
            }
            thumbnailUrl {
              ...UrlFields
            }
          }
        }
        status
        errors {
          ...ErrorFields
        }
      }
    }
  `}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac,providedIn:"root"});let o=e;return o})();var Qi=(()=>{let e=class e{constructor(){this.actions$=s(L),this.store=s(M),this.oktaFacade=s(F),this.getRecommendedBucketsGQLService=s(qi),this.loggingService=s(V),this.correlationId=Q(),this.watchQueryOptions=()=>({context:{graphql1:!0,headers:{"X-Correlation-ID":this.correlationId}}}),this.init$=B(()=>this.actions$.pipe(U(xe),oe(()=>this.store.select(Bn)),T(t=>{let n=t?.contentType??"all",r=ni(n);return this.fetchRecommendedBucketsGQLData({contentType:r})}),T(t=>b(ci({recommendedBuckets:t}))),w(t=>{let n=q(t);return this.loggingService.error(n,{stack:t.stack,correlationId:this.correlationId,source:"getRecommendedBuckets"}),b(li({error:n}))}))),this.fetchRecommendedBucketsGQLData=t=>this.getRecommendedBucketsGQLService.watch(t,this.watchQueryOptions()).valueChanges.pipe(C(n=>n.data.getRecommendedBuckets),x(n=>n.status==="SUCCESS"&&!!n.result),C(n=>({id:t.contentType,recommendedBuckets:n.result,loaded:!0})))}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})();var ht=(()=>{let e=class e extends z{constructor(){super(s(j)),this.document=H`
    query getNavFooter($input: CMSNavFooterInput!) {
      getNavFooter(input: $input) {
        status
        result {
          entryType
          previewMode
          footer {
            uid
            secondary {
              isPrimary
              actionId
              childId
              cssClass
              expandable
              icon
              level
              parentId
              text
              textAlt
              url {
                path
                target
                title
                fqdn
                fragment
                queryParams
              }
            }
            disclosures {
              isPrimary
              actionId
              childId
              cssClass
              expandable
              icon
              level
              parentId
              text
              textAlt
              url {
                path
                target
                title
                fqdn
                fragment
                queryParams
              }
            }
            social {
              image {
                path
                target
                title
                fqdn
                fragment
                queryParams
              }
              imageUrl {
                path
                target
                title
                fqdn
                fragment
                queryParams
              }
            }
            primary {
              isPrimary
              actionId
              childId
              cssClass
              expandable
              icon
              level
              parentId
              text
              textAlt
              url {
                path
                target
                title
                fqdn
                fragment
                queryParams
              }
            }
          }
          navigation {
            uid
            links {
              isPrimary
              actionId
              childId
              cssClass
              expandable
              icon
              level
              parentId
              text
              textAlt
              url {
                path
                target
                title
                fqdn
                fragment
                queryParams
              }
            }
            menu {
              isPrimary
              actionId
              childId
              children {
                isPrimary
                actionId
                childId
                children {
                  isPrimary
                  actionId
                  childId
                  cssClass
                  expandable
                  icon
                  level
                  parentId
                  text
                  textAlt
                  url {
                    path
                    target
                    title
                    fqdn
                    fragment
                    queryParams
                  }
                }
                cssClass
                expandable
                icon
                level
                parentId
                text
                textAlt
                url {
                  path
                  target
                  title
                  fqdn
                  fragment
                  queryParams
                }
              }
              cssClass
              expandable
              icon
              level
              parentId
              text
              textAlt
              url {
                path
                target
                title
                fqdn
                fragment
                queryParams
              }
            }
          }
        }
        errors {
          code
          message
        }
      }
    }
  `}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac,providedIn:"root"});let o=e;return o})();var zi=[P(pi,di),P(st,at),k(Qi),k(ut),Ie,ct,Gn,$n,_,ht];var ft=(()=>{let e=class e extends z{constructor(){super(s(j)),this.document=H`
    ${yn}
    ${gn}
    ${se}
    ${vn}
    ${bn}
    ${An}
    ${En}
    ${Tn}
    ${fn}
    query getCMSContent($input: CMSContentInput!) {
      getCMSContentByPath(input: $input) {
        status
        result {
          ... on CMSBasicPage {
            ...CMSBasicPageFields
          }
          ... on CMSBranchPage {
            ...CMSBranchPageFields
          }
          ... on CMSFundingOpportunity {
            ...CMSFundingOpportunityFields
          }
          ... on CMSPersonPage {
            ...CMSPersonsPageFields
          }
          ... on CMSNewsPage {
            ...CMSNewsFields
          }
          ... on CMSAscoInActionPage {
            ...CMSAscoInActionpageFields
          }
          ... on CMSStatementPage {
            ...CMSStatementPageFields
          }
          ... on CMSConferencePage {
            ...CMSConferencePageFields
          }
        }
        errors {
          ...ErrorFields
        }
      }
    }
  `}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac,providedIn:"root"});let o=e;return o})();var Hi=(()=>{let e=class e{constructor(){this.actions$=s(L),this.store=s(M),this.oktaFacade=s(F),this.getCMSContentGQL=s(ft),this.environment=s(D),this.loggingService=s(V),this.correlationId=Q(),this.watchQueryOptions=()=>({context:{graphql2:!0,headers:{"X-Correlation-ID":this.correlationId}}}),this.init$=B(()=>this.actions$.pipe(U(Fe),ce(()=>[this.store.pipe(X(Ln)),this.store.pipe(X(Ze("preview")))]),T(([,t,n])=>b(Gt()).pipe(he(Gt()),T(()=>{let a=(t||"").split("?")[0].split("#")[0],l=ri(n);return this.fetchGQLData({input:{path:a,previewMode:l}})}),C(r=>{let{data:a,id:l}=r;if(!a||a.status==="ERROR"||!a.result)throw new Error(a?.errors[0]?.message||"Request not found");let m={id:l,contentItem:{CMSBasicPage:null,CMSBranchPage:null,CMSFundingOpportunity:null,CMSPersonPage:null,CMSAscoInActionPage:null,CMSNewsPage:null,CMSStatementPage:null,CMSConferencePage:null}};return m.contentItem[a.result.__typename]=a.result,ti(m)}),w(r=>{let a=q(r);return b(oi({error:a}))})))))}fetchGQLData(t){return this.getCMSContentGQL.watch(t,I(I({},this.watchQueryOptions()),t.input.previewMode?{fetchPolicy:"network-only"}:{})).valueChanges.pipe(C(n=>{let r=t.input.path??"",a=t.input.previewMode??"";return{id:r+(r&&a?"-"+a:""),data:n.data.getCMSContentByPath,loaded:!0}}))}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})();var Ee=[ft,me,P(si,ai),k(Hi)];var Vi=(()=>{let e=class e{constructor(){this.oktaAuth=s(ae),this.window=s(ye)}ngOnInit(){this.signIn()}signIn(){return $(this,null,function*(){this.oktaAuth.setOriginalUri("/"),yield this.oktaAuth.signInWithRedirect({redirectUri:this.window.origin+"/login"})})}};e.\u0275fac=function(n){return new(n||e)},e.\u0275cmp=J({type:e,selectors:[["ace-sign-in"]],decls:1,vars:0,template:function(n,r){n&1&&ie(0,"div")},encapsulation:2,changeDetection:0});let o=e;return o})();var Yi=(()=>{let e=class e{constructor(){this.oktaAuth=s(ae),this.aceService=s(_)}ngOnInit(){if(this.aceService.isEmbargoEnv())this.oktaAuth.removeOriginalUri(),window.location.href="https://www.asco.org";else{let t=this.oktaAuth.getOriginalUri();window.location.href=t||"/"}}};e.\u0275fac=function(n){return new(n||e)},e.\u0275cmp=J({type:e,selectors:[["ace-logout-check"]],decls:1,vars:0,template:function(n,r){n&1&&ie(0,"div")},encapsulation:2,changeDetection:0});let o=e;return o})();var Ht=(()=>{let e=class e{constructor(){this.oktaAuth=s(ae),this.window=s(ye),this.aceService=s(_)}canActivate(){return $(this,null,function*(){return this.aceService.isEmbargoEnv()&&!(yield this.oktaAuth.isAuthenticated())?(this.aceService.startRedirect(),this.oktaAuth.setOriginalUri(this.window.location.toString()),yield this.oktaAuth.signInWithRedirect({redirectUri:this.window.origin+"/login"}),!1):!0})}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac,providedIn:"root"});let o=e;return o})();var Kr=[gi,ct,Ti,P(hi,fi),P(Ai,Ei),P(st,at),k(Ui,ut,$i)],ke=(o,e)=>({path:o,loadComponent:()=>import("./chunk-TVSAUKIE.js").then(i=>i.RecommendationsLandingPageComponent),data:{contentType:e}}),Ki=[{path:"",canActivate:[Ht],children:[{path:"",loadComponent:()=>import("./chunk-TR2JIQLM.js").then(o=>o.ExploreComponent),children:[{path:"",loadComponent:()=>import("./chunk-TVSAUKIE.js").then(o=>o.RecommendationsLandingPageComponent),pathMatch:"full",data:{contentType:"all"}},ke("abstracts","abstracts"),ke("slides","slides"),ke("posters","posters"),ke("videos","videos"),ke("journals","journals")],providers:zi},{path:"abstracts-presentations",loadComponent:()=>import("./chunk-3KJLLQFC.js").then(o=>o.BaseComponent),loadChildren:()=>import("./chunk-TAZG476N.js").then(o=>o.PRESENTATION_ROUTES)},{path:"abstracts-presentation",loadComponent:()=>import("./chunk-3KJLLQFC.js").then(o=>o.BaseComponent),children:[{path:":uid",loadComponent:()=>import("./chunk-6JYPLZGI.js").then(o=>o.AbstractsPresentationsComponent),data:{breadcrumbs:{label:"Abstracts & Presentations",link:"/abstracts-presentations"}}}],providers:Kr},{path:"career-development/grants-awards/grant-award-recipients",loadComponent:()=>import("./chunk-3KJLLQFC.js").then(o=>o.BaseComponent),children:[{path:"",loadComponent:()=>import("./chunk-SMR5LIDW.js").then(o=>o.GrantAwardRecipientsComponent)}]},{path:":param1/search",loadComponent:()=>import("./chunk-UZDYST4J.js").then(o=>o.ConferenceSearchComponent),data:{disableScrollToTop:!0},providers:[P(ot,nt),k(rt),Ie,it,Ee]},{path:"search",loadComponent:()=>import("./chunk-U2MFBN3D.js").then(o=>o.SearchComponent),data:{disableScrollToTop:!0},providers:[P(ot,nt),k(rt),Ie,it,Ee]}]},{path:"login",component:Bi},{path:"sign-in",component:Vi},{path:"logout",component:Yi},{path:"guidelines",redirectTo:"/practice-patients/guidelines",pathMatch:"full"},{path:"about-asco/press-center/news-releases",redirectTo:'/search?filters=%7B"contentTypes":%5B"News"%5D%7D&userInput=*&sortBy=Newest',pathMatch:"full"},{path:"**",loadComponent:()=>import("./chunk-CTWXCBV5.js").then(o=>o.CmsContentComponent),canActivate:[Ht],children:[{path:"**",loadComponent:()=>import("./chunk-T5MWASC6.js").then(o=>o.CmsLandingPageComponent),data:{initializeCmsContent:!0}}],providers:[Ee,P(ot,nt),k(rt),Ie,it]}];var Wi=(()=>{let e=class e{constructor(){this.actions$=s(L),this.store=s(M),this.oktaFacade=s(F),this.getCMSNavGQL=s(ht),this.environment=s(D),this.loggingService=s(V),this.correlationId=Q(),this.watchQueryOptions=()=>({context:{graphql2:!0,headers:{"X-Correlation-ID":this.correlationId}}}),this.init$=B(()=>this.actions$.pipe(U(be),ce(()=>[this.store.pipe(X(Ze("previewMode")))]),T(()=>this.fetchGQLData({input:{type:tt.NAVIGATION_AND_FOOTER,previewMode:!1}})),T(t=>b(lt({cmsNavigation:t}))),w(t=>{let n=q(t);return this.loggingService.error(n,{stack:t.stack,correlationId:this.correlationId,source:"getNavFooter"}),b(pt({error:n}))}))),this.fetchGQLData=t=>this.getCMSNavGQL.watch(t,this.watchQueryOptions()).valueChanges.pipe(C(n=>n.data.getNavFooter),x(n=>n.status==="SUCCESS"&&!!n.result),C(n=>n.result))}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})();function Zi(o,e){console.log("Prod Mode Enabled:",o.production),console.log("DataDog Live Enabled:",o.datadog_rum?.live_config?.live_enable),o.production&&(console.log("Enable Production"),void 0),o.datadog_rum?.live_config?.live_enable&&Ji(e)!==null&&(console.log("Enable DataDog Live RUM"),console.log("DataDog Environment:",o.datadog_rum?.live_config.env),console.log("DataDog Service:",o.datadog_rum?.live_config.service),console.log("DataDog Version:",o.datadog_rum?.live_config.version),de.init({applicationId:o.datadog_rum?.live_config.applicationId,clientToken:o.datadog_rum?.live_config.clientToken,site:"datadoghq.com",env:o.datadog_rum?.live_config.env,service:o.datadog_rum?.live_config.service,version:o.datadog_rum?.live_config.version,sessionSampleRate:60,sessionReplaySampleRate:50,traceSampleRate:100,trackingConsent:Ji(e),trackUserInteractions:!0,allowedTracingUrls:[/https:\/\/.*\.asco\.org/]}))}function Ji(o){let e="oneTrustPreferenceData";if(o.get(e)){let i=JSON.parse(o.get(e));if(i[2]?.TransactionType===ve.DECLINE)return"not-granted";if(i[2]?.TransactionType===ve.CONFIRMED)return"granted"}}var Xi=(()=>{let e=class e{constructor(){this.actions$=s(L),this.aceService=s(_),this.trackAnyInits$=B(()=>this.actions$.pipe(U(Me,xe,Fe),Tt(t=>{t.type===Me.type||t.type===xe.type?this.aceService.setSource("NONCMS"):t.type===Fe.type&&this.aceService.setSource("CMS")})),{dispatch:!1})}};e.\u0275fac=function(n){return new(n||e)},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})();var er=new Z("apollo-cache"),Vt={providers:[k(Rn),P(xn,Mn),F,bo(Kn),mt,jo(Go()),k(Wi),qo($o({includePostRequests:!1,includeRequestsWithAuthHeaders:!1,includeHeaders:["Cache-Control"]})),Vo(Ki),on(I({router:Pn,cmsNavigation:Ri},Un)),k(jn),Dn(),Pi(),{provide:D,useValue:R},wo(()=>Wr(s(Je),s(we))()),{provide:et,useFactory:o=>(Object.assign(R,I({},o.get("CONFIG_KEY",R))),{oktaAuth:new sn({redirectUri:R.oktaConfig.redirectUri,issuer:R.oktaConfig.issuer,clientId:R.oktaConfig.clientId,scopes:R.oktaConfig.scopes})}),deps:[Je]},j,{provide:er,useValue:new mn},{provide:un,useFactory:es,deps:[Je,Di,er,No,He,et]},an,{provide:Lt,useClass:Lt},{provide:$e,useClass:pn},_,Ee,k(Xi)]};function Wr(o,e){let i=s(le);return()=>{if(pe(i)){Object.assign(R,I({},o.get("CONFIG_KEY",R)));let t=document.getElementById("adobe-analytics-tag");t&&R?.adobeSrc?t.src=R.adobeSrc:t&&t.remove(),Zi(R,e)}}}var Jr=(o,e,i,t,n)=>i?K(I({},e),{authorization:i}):o?I(I({},e),t?{"x-api-key":t}:{}):I(I({},e),n?{authorization:n}:{}),Zr=(o,e)=>$(null,null,function*(){if(!e||o.isLoginRedirect())return null;let t=(yield o.tokenManager.getTokens())?.accessToken;return t&&!o.tokenManager.hasExpired(t)?t.accessToken??null:t?(yield o.getOrRenewAccessToken())??null:null}),Xr=(o,e,i,t,n,r)=>$(null,null,function*(){let a=yield Zr(o,e);i.setContext({uri:t,headers:Jr(n,r,a,R.api?.key,R.api2?.authorization)})});function es(o,e,i){let t=s(le),n=s(et).oktaAuth,r=pe(t);Object.assign(R,I({},o.get("CONFIG_KEY",R)));let a=new Re((m,p)=>{let u=m.getContext(),c=u.headers||{},d=!!u.graphql1,S=d?R?.api?.uri:R.api2?.uri;return new We(f=>{Xr(n,r,m,S,d,c).then(()=>p(m).subscribe(f)).catch(g=>f.error(g))})});return{link:Re.from([a,e.create({uri:R.api.uri})]),cache:i,ssrMode:!0,ssrForceFetchDelay:100}}var Pe="PERFORM_ACTION",ts="REFRESH",sr="RESET",ar="ROLLBACK",cr="COMMIT",lr="SWEEP",pr="TOGGLE_ACTION",os="SET_ACTIONS_ACTIVE",dr="JUMP_TO_STATE",mr="JUMP_TO_ACTION",so="IMPORT_STATE",ur="LOCK_CHANGES",hr="PAUSE_RECORDING",Te=class{constructor(e,i){if(this.action=e,this.timestamp=i,this.type=Pe,typeof e.type>"u")throw new Error('Actions may not have an undefined "type" property. Have you misspelled a constant?')}},Yt=class{constructor(){this.type=ts}},Kt=class{constructor(e){this.timestamp=e,this.type=sr}},Wt=class{constructor(e){this.timestamp=e,this.type=ar}},Jt=class{constructor(e){this.timestamp=e,this.type=cr}},Zt=class{constructor(){this.type=lr}},Xt=class{constructor(e){this.id=e,this.type=pr}};var eo=class{constructor(e){this.index=e,this.type=dr}},to=class{constructor(e){this.actionId=e,this.type=mr}},oo=class{constructor(e){this.nextLiftedState=e,this.type=so}},no=class{constructor(e){this.status=e,this.type=ur}},io=class{constructor(e){this.status=e,this.type=hr}};var St=new Z("@ngrx/store-devtools Options"),tr=new Z("@ngrx/store-devtools Initial Config");function fr(){return null}var ns="NgRx Store DevTools";function is(o){let e={maxAge:!1,monitor:fr,actionSanitizer:void 0,stateSanitizer:void 0,name:ns,serialize:!1,logOnly:!1,autoPause:!1,trace:!1,traceLimit:75,features:{pause:!0,lock:!0,persist:!0,export:!0,import:"custom",jump:!0,skip:!0,reorder:!0,dispatch:!0,test:!0},connectInZone:!1},i=typeof o=="function"?o():o,t=i.logOnly?{pause:!0,export:!0,test:!0}:!1,n=i.features||t||e.features;n.import===!0&&(n.import="custom");let r=Object.assign({},e,{features:n},i);if(r.maxAge&&r.maxAge<2)throw new Error(`Devtools 'maxAge' cannot be less than 2, got ${r.maxAge}`);return r}function or(o,e){return o.filter(i=>e.indexOf(i)<0)}function gr(o){let{computedStates:e,currentStateIndex:i}=o;if(i>=e.length){let{state:n}=e[e.length-1];return n}let{state:t}=e[i];return t}function Oe(o){return new Te(o,+Date.now())}function rs(o,e){return Object.keys(e).reduce((i,t)=>{let n=Number(t);return i[n]=yr(o,e[n],n),i},{})}function yr(o,e,i){return K(I({},e),{action:o(e.action,i)})}function ss(o,e){return e.map((i,t)=>({state:Cr(o,i.state,t),error:i.error}))}function Cr(o,e,i){return o(e,i)}function Sr(o){return o.predicate||o.actionsSafelist||o.actionsBlocklist}function as(o,e,i,t){let n=[],r={},a=[];return o.stagedActionIds.forEach((l,m)=>{let p=o.actionsById[l];p&&(m&&ao(o.computedStates[m],p,e,i,t)||(r[l]=p,n.push(l),a.push(o.computedStates[m])))}),K(I({},o),{stagedActionIds:n,actionsById:r,computedStates:a})}function ao(o,e,i,t,n){let r=i&&!i(o,e.action),a=t&&!e.action.type.match(t.map(m=>nr(m)).join("|")),l=n&&e.action.type.match(n.map(m=>nr(m)).join("|"));return r||a||l}function nr(o){return o.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")}function vr(o){return{ngZone:o?s(Qe):null,connectInZone:o}}var vt=(()=>{let e=class e extends Ye{};e.\u0275fac=(()=>{let t;return function(r){return(t||(t=Eo(e)))(r||e)}})(),e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})(),gt={START:"START",DISPATCH:"DISPATCH",STOP:"STOP",ACTION:"ACTION"},ro=new Z("@ngrx/store-devtools Redux Devtools Extension"),Ir=(()=>{let e=class e{constructor(t,n,r){this.config=n,this.dispatcher=r,this.zoneConfig=vr(this.config.connectInZone),this.devtoolsExtension=t,this.createActionStreams()}notify(t,n){if(this.devtoolsExtension)if(t.type===Pe){if(n.isLocked||n.isPaused)return;let r=gr(n);if(Sr(this.config)&&ao(r,t,this.config.predicate,this.config.actionsSafelist,this.config.actionsBlocklist))return;let a=this.config.stateSanitizer?Cr(this.config.stateSanitizer,r,n.currentStateIndex):r,l=this.config.actionSanitizer?yr(this.config.actionSanitizer,t,n.nextActionId):t;this.sendToReduxDevtools(()=>this.extensionConnection.send(l,a))}else{let r=K(I({},n),{stagedActionIds:n.stagedActionIds,actionsById:this.config.actionSanitizer?rs(this.config.actionSanitizer,n.actionsById):n.actionsById,computedStates:this.config.stateSanitizer?ss(this.config.stateSanitizer,n.computedStates):n.computedStates});this.sendToReduxDevtools(()=>this.devtoolsExtension.send(null,r,this.getExtensionConfig(this.config)))}}createChangesObservable(){return this.devtoolsExtension?new te(t=>{let n=this.zoneConfig.connectInZone?this.zoneConfig.ngZone.runOutsideAngular(()=>this.devtoolsExtension.connect(this.getExtensionConfig(this.config))):this.devtoolsExtension.connect(this.getExtensionConfig(this.config));return this.extensionConnection=n,n.init(),n.subscribe(r=>t.next(r)),n.unsubscribe}):bt}createActionStreams(){let t=this.createChangesObservable().pipe(So()),n=t.pipe(x(u=>u.type===gt.START)),r=t.pipe(x(u=>u.type===gt.STOP)),a=t.pipe(x(u=>u.type===gt.DISPATCH),C(u=>this.unwrapAction(u.payload)),De(u=>u.type===so?this.dispatcher.pipe(x(c=>c.type===Bt),ho(1e3),go(1e3),C(()=>u),w(()=>b(u)),yo(1)):b(u))),m=t.pipe(x(u=>u.type===gt.ACTION),C(u=>this.unwrapAction(u.payload))).pipe(Be(r)),p=a.pipe(Be(r));this.start$=n.pipe(Be(r)),this.actions$=this.start$.pipe(T(()=>m)),this.liftedActions$=this.start$.pipe(T(()=>p))}unwrapAction(t){return typeof t=="string"?(0,eval)(`(${t})`):t}getExtensionConfig(t){let n={name:t.name,features:t.features,serialize:t.serialize,autoPause:t.autoPause??!1,trace:t.trace??!1,traceLimit:t.traceLimit??75};return t.maxAge!==!1&&(n.maxAge=t.maxAge),n}sendToReduxDevtools(t){try{t()}catch(n){console.warn("@ngrx/store-devtools: something went wrong inside the redux devtools",n)}}};e.\u0275fac=function(n){return new(n||e)(O(ro),O(St),O(vt))},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})(),Ct={type:Dt},cs="@ngrx/store-devtools/recompute",ls={type:cs};function br(o,e,i,t,n){if(t)return{state:i,error:"Interrupted by an error up the chain"};let r=i,a;try{r=o(i,e)}catch(l){a=l.toString(),n.handleError(l)}return{state:r,error:a}}function yt(o,e,i,t,n,r,a,l,m){if(e>=o.length&&o.length===r.length)return o;let p=o.slice(0,e),u=r.length-(m?1:0);for(let c=e;c<u;c++){let d=r[c],S=n[d].action,f=p[c-1],g=f?f.state:t,G=f?f.error:void 0,W=a.indexOf(d)>-1?f:br(i,S,g,G,l);p.push(W)}return m&&p.push(o[o.length-1]),p}function ps(o,e){return{monitorState:e(void 0,{}),nextActionId:1,actionsById:{0:Oe(Ct)},stagedActionIds:[0],skippedActionIds:[],committedState:o,currentStateIndex:0,computedStates:[],isLocked:!1,isPaused:!1}}function ds(o,e,i,t,n={}){return r=>(a,l)=>{let{monitorState:m,actionsById:p,nextActionId:u,stagedActionIds:c,skippedActionIds:d,committedState:S,currentStateIndex:f,computedStates:g,isLocked:G,isPaused:E}=a||e;a||(p=Object.create(p));function W(N){let v=N,ee=c.slice(1,v+1);for(let Y=0;Y<ee.length;Y++)if(g[Y+1].error){v=Y,ee=c.slice(1,v+1);break}else delete p[ee[Y]];d=d.filter(Y=>ee.indexOf(Y)===-1),c=[0,...c.slice(v+1)],S=g[v].state,g=g.slice(v),f=f>v?f-v:0}function ue(){p={0:Oe(Ct)},u=1,c=[0],d=[],S=g[f].state,f=0,g=[]}let y=0;switch(l.type){case ur:{G=l.status,y=1/0;break}case hr:{E=l.status,E?(c=[...c,u],p[u]=new Te({type:"@ngrx/devtools/pause"},+Date.now()),u++,y=c.length-1,g=g.concat(g[g.length-1]),f===c.length-2&&f++,y=1/0):ue();break}case sr:{p={0:Oe(Ct)},u=1,c=[0],d=[],S=o,f=0,g=[];break}case cr:{ue();break}case ar:{p={0:Oe(Ct)},u=1,c=[0],d=[],f=0,g=[];break}case pr:{let{id:N}=l;d.indexOf(N)===-1?d=[N,...d]:d=d.filter(ee=>ee!==N),y=c.indexOf(N);break}case os:{let{start:N,end:v,active:ee}=l,Y=[];for(let It=N;It<v;It++)Y.push(It);ee?d=or(d,Y):d=[...d,...Y],y=c.indexOf(N);break}case dr:{f=l.index,y=1/0;break}case mr:{let N=c.indexOf(l.actionId);N!==-1&&(f=N),y=1/0;break}case lr:{c=or(c,d),d=[],f=Math.min(f,c.length-1);break}case Pe:{if(G)return a||e;if(E||a&&ao(a.computedStates[f],l,n.predicate,n.actionsSafelist,n.actionsBlocklist)){let v=g[g.length-1];g=[...g.slice(0,-1),br(r,l.action,v.state,v.error,i)],y=1/0;break}n.maxAge&&c.length===n.maxAge&&W(1),f===c.length-1&&f++;let N=u++;p[N]=l,c=[...c,N],y=c.length-1;break}case so:{({monitorState:m,actionsById:p,nextActionId:u,stagedActionIds:c,skippedActionIds:d,committedState:S,currentStateIndex:f,computedStates:g,isLocked:G,isPaused:E}=l.nextLiftedState);break}case Dt:{y=0,n.maxAge&&c.length>n.maxAge&&(g=yt(g,y,r,S,p,c,d,i,E),W(c.length-n.maxAge),y=1/0);break}case Bt:{if(g.filter(v=>v.error).length>0)y=0,n.maxAge&&c.length>n.maxAge&&(g=yt(g,y,r,S,p,c,d,i,E),W(c.length-n.maxAge),y=1/0);else{if(!E&&!G){f===c.length-1&&f++;let v=u++;p[v]=new Te(l,+Date.now()),c=[...c,v],y=c.length-1,g=yt(g,y,r,S,p,c,d,i,E)}g=g.map(v=>K(I({},v),{state:r(v.state,ls)})),f=c.length-1,n.maxAge&&c.length>n.maxAge&&W(c.length-n.maxAge),y=1/0}break}default:{y=1/0;break}}return g=yt(g,y,r,S,p,c,d,i,E),m=t(m,l),{monitorState:m,actionsById:p,nextActionId:u,stagedActionIds:c,skippedActionIds:d,committedState:S,currentStateIndex:f,computedStates:g,isLocked:G,isPaused:E}}}var ir=(()=>{let e=class e{constructor(t,n,r,a,l,m,p,u){let c=ps(p,u.monitor),d=ds(p,c,m,u.monitor,u),S=At(At(n.asObservable().pipe(vo(1)),a.actions$).pipe(C(Oe)),t,a.liftedActions$).pipe(mo(po)),f=r.pipe(C(d)),g=vr(u.connectInZone),G=new lo(1);this.liftedStateSubscription=S.pipe(Le(f),rr(g),Co(({state:ue},[y,N])=>{let v=N(ue,y);return y.type!==Pe&&Sr(u)&&(v=as(v,u.predicate,u.actionsSafelist,u.actionsBlocklist)),a.notify(y,v),{state:v,action:y}},{state:c,action:null})).subscribe(({state:ue,action:y})=>{if(G.next(ue),y.type===Pe){let N=y.action;l.next(N)}}),this.extensionStartSubscription=a.start$.pipe(rr(g)).subscribe(()=>{this.refresh()});let E=G.asObservable(),W=E.pipe(C(gr));Object.defineProperty(W,"state",{value:Ko(W,{manualCleanup:!0,requireSync:!0})}),this.dispatcher=t,this.liftedState=E,this.state=W}ngOnDestroy(){this.liftedStateSubscription.unsubscribe(),this.extensionStartSubscription.unsubscribe()}dispatch(t){this.dispatcher.next(t)}next(t){this.dispatcher.next(t)}error(t){}complete(){}performAction(t){this.dispatch(new Te(t,+Date.now()))}refresh(){this.dispatch(new Yt)}reset(){this.dispatch(new Kt(+Date.now()))}rollback(){this.dispatch(new Wt(+Date.now()))}commit(){this.dispatch(new Jt(+Date.now()))}sweep(){this.dispatch(new Zt)}toggleAction(t){this.dispatch(new Xt(t))}jumpToAction(t){this.dispatch(new to(t))}jumpToState(t){this.dispatch(new eo(t))}importState(t){this.dispatch(new oo(t))}lockChanges(t){this.dispatch(new no(t))}pauseRecording(t){this.dispatch(new io(t))}};e.\u0275fac=function(n){return new(n||e)(O(vt),O(Ye),O(Jo),O(Ir),O(Xo),O($e),O(Wo),O(St))},e.\u0275prov=h({token:e,factory:e.\u0275fac});let o=e;return o})();function rr({ngZone:o,connectInZone:e}){return i=>e?new te(t=>i.subscribe({next:n=>o.run(()=>t.next(n)),error:n=>o.run(()=>t.error(n)),complete:()=>o.run(()=>t.complete())})):i}var ms=new Z("@ngrx/store-devtools Is Devtools Extension or Monitor Present");function us(o,e){return!!o||e.monitor!==fr}function hs(){let o="__REDUX_DEVTOOLS_EXTENSION__";return typeof window=="object"&&typeof window[o]<"u"?window[o]:null}function fs(o){return o.state}function Ar(o={}){return Ue([Ir,vt,ir,{provide:tr,useValue:o},{provide:ms,deps:[ro,St],useFactory:us},{provide:ro,useFactory:hs},{provide:St,deps:[tr],useFactory:is},{provide:en,deps:[ir],useFactory:fs},{provide:Zo,useExisting:vt}])}var Er=!1;Er&&Vt.providers.push(Ar({maxAge:25,logOnly:Er,autoPause:!0,trace:!1,traceLimit:75,connectInZone:!0}));Uo(Oi,Vt);
