// Value legal discards against a uniformly shuffled surrogate stock.
// The caller supplies only observed cards, public level and trigger coefficients.
// No game, input, files, or networking access.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <vector>
#include <numeric>
using std::min; using std::max;
namespace {
struct Card {
    int r,s,v,ok,face; double c,x,b; int times; double px,pb,holdx,holdm;
    int wild;
    Card()=default;
    explicit Card(const double *d):r(d[0]),s(d[1]),v(d[2]),ok(d[3]),face(d[4]),c(d[5]),x(d[6]),b(d[7]),times(d[8]),px(d[9]),pb(d[10]),holdx(d[11]),holdm(d[12]),wild(d[13]){}
};
inline int count(int x){return __builtin_popcount(x);}
inline int idx(int x){return __builtin_ctz(x);}
inline bool straight(int ranks,bool shortcut){
    ranks|=((ranks>>14)&1)<<1;
    if(!shortcut){return (ranks&(ranks>>1)&(ranks>>2)&(ranks>>3)&(ranks>>4))!=0;}
    int last=-5,n=0;
    for(int i=ranks;i;i&=i-1){int z=idx(i);n=(z-last<=2)?n+1:1;last=z;if(n>=5)return true;}
    return false;
}
struct Eval {
    const int n,full,force,chad,photo,splash,fist,need5,allow,interact,shortcut,held_on,blue,black;
    const double *late;
    // Optional incremental coefficients for a sequence of hands.
    const int *played=nullptr;
    const double *again=nullptr;
    double green=0.,bus=0.,trousers=0.,chips=0.;
    int stride=5;
    const Card* a[13];
    Eval(const int *cfg,const double *tab):n(cfg[0]),full((1<<n)-1),force(cfg[1]),chad(cfg[2]),photo(cfg[3]),splash(cfg[4]),fist(cfg[5]),need5(cfg[6]),allow(cfg[7]),interact(cfg[8]),shortcut(cfg[9]),held_on(cfg[10]),blue(cfg[11]),black(cfg[12]),late(tab){}
    inline double score(int mask,int &kindout,bool as_displayed=false){
        const int p=count(mask);
        if(p>5||!p||(need5&&p!=5)||(mask&force)!=force)return 0;
        int r=0,doub=0,trips=0,quad=0,five=0,flush=15,stones=0;
        int highest=-1,highmask=0;
        for(int l=mask;l;l&=l-1){
            const Card&c=*a[idx(l)];
            int bit=1<<c.r;
            if(!c.r){stones|=l&-l;flush=0;continue;}
            five|=quad&bit;quad|=trips&bit;trips|=doub&bit;doub|=r&bit;r|=bit;flush&=c.s;
            if(c.r>highest){highest=c.r;highmask=l&-l;}
        }
        bool st=p==5&&count(r)==5&&straight(r,shortcut);bool fl=p==5&&flush;
        int kind=five?(fl?11:9):(trips&&count(doub)>1)?(fl?10:6):st&&fl?8:quad?7:fl?5:st?4:trips?3:count(doub)>1?2:doub?1:0;
        kindout=kind;
        if(!(allow&(1<<kind)))return 0;
        int scoring=mask;
        if(!splash&&kind==0)scoring=stones|highmask;
        else if(!splash&&(kind==1||kind==2||kind==3||kind==7)){
            scoring=stones;
            for(int l=mask;l;l&=l-1)if(doub&(1<<a[idx(l)]->r))scoring|=l&-l;
        }
        if(!as_displayed&&!interact&&!need5&&!force&&mask!=scoring)return 0;
        int good=0,firstFace=0;int hmask=full^mask;
        for(int l=scoring;l;l&=l-1){
            auto &c=*a[idx(l)];if(c.ok){good|=l&-l;if(c.face)firstFace|=l&-l;}
        }
        bool allblack=true;
        double hm=0.,hx=1.;int lv=99,lowbit=0;
        if(held_on||black){
          if(fist)for(int l=hmask;l;l&=l-1){
            auto&c=*a[idx(l)];
            if(c.r&&c.r<=lv){lv=c.r;lowbit=l&-l;}
          }
          for(int l=hmask;l;l&=l-1){
            auto&c=*a[idx(l)];
            if(!(c.s&5))allblack=false;

            hx*=c.holdx;hm=hm*c.holdx+c.holdm;
            if(lowbit==(l&-l)&&c.ok)hm+=c.v*2*fist;
          }

        }
        int condition=0;
        if(blue) {
            int suits=0,visible=0,wilds=0;
            for(int l=scoring;l;l&=l-1) {
                auto& card=*a[idx(l)];
                if(card.wild){wilds+=card.ok; continue;}
                if(card.ok)visible|=card.s;
                if(blue&2){
                    int left=card.s&~suits;
                    for(int bit:{2,8,1,4})if(left & bit){suits|=bit;break;}
                }
            }
            if((blue&1)&&int(!(visible&4))+int(!(visible&11))<=wilds)condition|=1;
            if((blue&2)&&count(suits)+wilds>=4)condition|=2;
        }
        const double *tbl=played&&played[kind]?again:late;
        const double *t=tbl+stride*(288*condition+(((kind*6+p)*2+int(firstFace!=0))*2+int(allblack)));
        const double adjust=played ? green*t[5]+bus*t[6]+trousers*t[7]+played[kind]*t[8]:0.;
        const double dc=t[0]+t[2]+chips,fm=hx*t[3],ma=hm*t[3]+t[4]+adjust;
        if(good==0)return dc*(t[1]*fm+ma);
        if(as_displayed) {
            double chips=dc,m=t[1];
            bool triggered=false;
            for(int l=good;l;l&=l-1){
                const auto &card=*a[idx(l)];
                const bool use_photo=photo&&card.face&&!triggered;
                triggered=triggered||use_photo;
                const double x=use_photo?card.px:card.x, b=use_photo?card.pb:card.b;
                const int repeats=card.times+((l&-l)==(scoring&-scoring)?chad:0);
                chips+=card.c*repeats;
                for(int i=0;i<repeats;i++)m=m*x+b;
            }
            return std::floor(chips*(m*fm+ma)+.00000001);
        }
        double best=0;
        int mults=0;
        for(int l=good;l;l&=l-1)if(a[idx(l)]->x>1.000000001)mults|=l&-l;
        int possible=chad?good:(photo&&firstFace?firstFace:(good&~mults?good&~mults:good));
        for(int l=possible;l;l&=l-1){
            int pivot=l&-l,done=0;
            double chips=dc,m=t[1];
            auto apply=[&](int bit,int extra){
                const auto&c=*a[idx(bit)];
                bool f=photo&&c.face&&!done;
                double x=f?c.px:c.x,b=f?c.pb:c.b;
                if(f)done=1;
                int times=c.times+extra;chips+=c.c*times;
                if(x==1.)m+=b*times;else for(int r=0;r<times;r++)m=m*x+b;
            };
            int rem=good^pivot;
            if(!chad&&photo&&firstFace) {
                int prefix=rem&~mults&~firstFace;
                for(int left=prefix;left;left&=left-1)apply(left&-left,0);
                rem^=prefix;
            }
            apply(pivot,chad);
            for(int l=rem&~mults;l;l&=l-1)apply(l&-l,0);
            for(int l=rem&mults;l;l&=l-1)apply(l&-l,0);
            best=max(best,chips*(m*fm+ma));
            if(!chad&&(!photo||!firstFace))break;
        }
        return std::floor(best+.00000001);
    }
    double opt(int &chosen){
        double best=-1.;chosen=0;
        for(int m=1;m<=full;m++){
            int k=0;double z=score(m,k);
            if(z>best){best=z;chosen=m;}
        }
        return best;
    }
};
struct Draw { int mask;double util,exp,hit,better;int cnt; };
struct Rng {
    uint64_t state;
    int next(int n){
        state^=state<<13;state^=state>>7;state^=state<<17;
        return (int)(((state>>32)*n)>>32);
    }
};
}
namespace {
int compare_draws(const int *cfg,const double*cards,const double*late,
                          int stock_size,int nc,const int *choices,int rounds,double gap,
                          double quota,double now,double*output,uint64_t seed,bool last){
    if(cfg[0]<1||cfg[0]>11||stock_size<1||stock_size>100||nc<1||nc>2100||rounds<=0||rounds>1000||gap<=0)return -1;
    std::array<Card,116> storage;
    for(int i=0;i<cfg[0]+stock_size;i++)storage[i]=Card(cards+14*i);
    Eval ev(cfg,late);
    for(int i=0;i<cfg[0];i++)ev.a[i]=&storage[i];
    std::vector<Draw> plans;
    for(int i=0;i<nc;i++){
        int m=choices[i];
        if(m>0&&m<=ev.full&&count(m)<=min(stock_size,5))plans.push_back({m,0.,0.,0.,0.,0});
    }
    if(plans.empty())return 0;
    Rng r{seed?seed:73831871ull};
    int deck[101];std::iota(deck,deck+stock_size,cfg[0]);
    double scale=max(20.,quota),cap=std::min(gap,2.6*scale);
    for(int stage=0;stage<3;stage++){
        int num=stage==0?rounds:stage==1?rounds*4:rounds*(last?16:10);
        if(plans.size()==1)num=rounds;
        for(int it=0;it<num;it++){
            for(int j=0;j<std::min(stock_size,5);j++)std::swap(deck[j],deck[j+r.next(stock_size-j)]);
            for(auto &q:plans){
                int c=0;
                for(int l=q.mask;l;l&=l-1)ev.a[idx(l)]=&storage[deck[c++]];
                int taken=0;
                double score=ev.opt(taken);
                double outcome=min(score,gap),clear=(score>=gap);
                double safe=std::min(score/scale,1.),exceed=std::min(outcome,cap)/scale;
                // A one-hand blind prioritizes crossing the line over maximising raw chips.
                // A last discard cannot be spent on an almost-certain near miss.
                // A bound on expected points breaks a tie in the number of clears.
                q.util+=last ? clear*15.+safe*.12 :
                    (gap<=quota*1.01?clear*2.6+safe*.78 : (.89*exceed+.26*safe+.37*clear));
                q.exp+=outcome;q.hit+=clear;q.better+=score>now;q.cnt++;
                for(int l=q.mask;l;l&=l-1)ev.a[idx(l)]=&storage[idx(l)];
            }
        }
        std::sort(plans.begin(),plans.end(),[](const Draw&a,const Draw&b){return a.util/a.cnt>b.util/b.cnt;});
        if(plans.size()>1)plans.resize(std::min(plans.size(),stage==0?(last?size_t(17):size_t(9)):size_t(4)));
    }
    int n=0;
    for(auto&q:plans){output[5*n]=q.mask;output[5*n+1]=q.util/q.cnt;output[5*n+2]=q.exp/q.cnt;output[5*n+3]=q.hit/q.cnt;output[5*n+4]=q.better/q.cnt;n++;}
    return n;
}
}
extern "C" int drawcalc(const int *cfg,const double*cards,const double*late,
                          int stock_size,int nc,const int *choices,int rounds,double gap,
                          double quota,double now,double*output,uint64_t seed){
    return compare_draws(cfg,cards,late,stock_size,nc,choices,rounds,gap,quota,now,output,seed,false);
}
extern "C" int finish_draw(const int *cfg,const double*cards,const double*late,
                          int stock_size,int nc,const int *choices,int rounds,double gap,
                          double quota,double now,double*output,uint64_t seed){
    return compare_draws(cfg,cards,late,stock_size,nc,choices,rounds,gap,quota,now,output,seed,true);
}
extern "C" double probe(const int*cfg,const double*cards,const double*late,int mask){
    if(cfg[0]<1||cfg[0]>11||mask<0||mask>=(1<<cfg[0]))return -1;
    std::array<Card,12> storage;
    Eval ev(cfg,late);
    for(int i=0;i<cfg[0];i++){storage[i]=Card(cards+14*i);ev.a[i]=&storage[i];}
    int k=0;
    if(mask)return ev.score(mask,k);
    return ev.opt(k);
}


// Evaluate a synthetic distribution of visible hands, shared by all offers.
// The permutation array contains only indices into the surrogate population.
extern "C" int panel_eval(const int *cfg,const double *features,const double *late,
                           const int *samples,int card_n,int num,double *out) {
    if (cfg[0]<1||cfg[0]>11||card_n>100||card_n<cfg[0]||num<1||num>2048) return -1;
    std::array<Card,100> stock;
    for (int i=0;i<card_n;i++) stock[i]=Card(features+14*i);
    Eval evaluator(cfg,late);
    for(int j=0;j<num;j++) {
        for (int i=0;i<cfg[0];i++) {
            int index=samples[j*cfg[0]+i];
            if(index<0||index>=card_n)return -2;
            evaluator.a[i]=&stock[index];
        }
        int selected=0;
        double best=evaluator.opt(selected);
        int kind=0;
        if(selected)evaluator.score(selected,kind);
        out[2*j]=best;out[2*j+1]=kind;
    }
    return num;
}


// Compare fixed legal choices over independent hypothetical fills of face-down
// positions. Do not optimize knowing the fill. Every choice gets the same draws.
extern "C" int uncertain_hand(const int *cfg,const double *cards,const double *late,
            int pool,int unknown,int num,double gap,uint64_t seed,double *summary){
    const int n=cfg[0];
    if(n<1||n>11||pool>100||unknown<=0||unknown>=(1<<n)||pool<count(unknown)||num<1||num>4096)return -1;
    std::array<Card,112> storage;
    Eval evaluator(cfg,late);
    for(int i=0;i<n+pool;i++)storage[i]=Card(cards+14*i);
    for(int i=0;i<n;i++)evaluator.a[i]=&storage[i];
    int stack[101];
    std::iota(stack,stack+pool,n);
    Rng rng{seed?seed:7343658ull};
    for(int rep=0;rep<num;rep++){
        int i=0;
        for(int t=unknown;t;t&=t-1){
            std::swap(stack[i],stack[i+rng.next(pool-i)]);
            evaluator.a[idx(t)]=&storage[stack[i++]];
        }
        for(int m=1;m<=evaluator.full;m++){
            if(count(m)>5||(m&evaluator.force)!=evaluator.force)continue;
            int kind=0;
            double total=evaluator.score(m,kind,true);
            summary[m*3]+=total>=gap;
            summary[m*3+1]+=min(gap,total);
            summary[m*3+2]+=total;
        }
    }
    return num;
}

// Two hands left. "stock" is the player's public inventory minus observed
// cards. All candidate first decisions face the same surrogate shuffle.
// Later moves only see cards that the simulated player has already drawn.
namespace {
inline double quality(const Card& c) {
    if (!c.ok) return -10.;
    return c.c*.65+c.b*3.+(c.x-1.)*42.+c.v*.35+(c.times-1)*12.
           +(c.holdx-1.)*95.+c.holdm*4.;
}
int extra_discards(Eval &ev,int best,double score,double need,int room) {
    int protect=0, premium=0, pairs=0;
    int seen=0,duplicates=0;
    for(int i=0;i<ev.n;i++){
        const Card& c=*ev.a[i];
        if(c.holdx>1.001||c.holdm>0)protect|=1<<i;
        if(quality(c)>=20)premium|=1<<i;
        if(c.r){duplicates|=seen&(1<<c.r);seen|=1<<c.r;}
    }
    for(int i=0;i<ev.n;i++)if(duplicates&(1<<ev.a[i]->r))pairs|=1<<i;
    int target=best;
    if(score<need*.65&&count(best)==1&&!(best&premium))target=pairs?pairs:premium;
    // A four-flush or four-card run can rescue a weak high-card play.
    if(count(best)<=2&&score<need*.78&&!(best&premium)){
        double high=score;
        for(int m=1;m<=ev.full;m++){
            if(count(m)!=4)continue;
            int st=15,r=0;
            for(int l=m;l;l&=l-1){
                auto &c=*ev.a[idx(l)];
                st&=c.s;
                if(c.r)r|=1<<c.r;
            }
            double u=0;
            for(int k=4;k<=5;k++){
                bool possible=k==5?bool(st):false;
                if(k==4&&count(r)==4)
                    for(int a=2;a<=14&&!possible;a++)possible=straight(r|(1<<a),ev.shortcut);
                if(!possible||!(ev.allow&(1<<k)))continue;
                auto t=ev.late+((k*6+5)*4)*ev.stride;
                u=max(u,(t[0]+t[2]+33)*(t[1]*t[3]+t[4]));
            }
            if(u>high*1.25){target=m;high=u;}
        }
    }
    int m=ev.full&~(target|protect);
    if(!m&&count(best)>3)m=ev.full&~best;
    if(!m)return 0;
    while(count(m)>room){
        int at=idx(m);
        for(int l=m;l;l&=l-1)
            if(quality(*ev.a[idx(l)])>quality(*ev.a[at]))at=idx(l);
        m^=1<<at;
    }
    return m;
}
int width_for(Eval& ev,int first,double score,int kind){
    if(!first||count(first)>=5||ev.need5)return first;
    // In the discard-first branch, cycle weak unscored kickers only if the
    // score and the hand category are preserved. A strong pair stays together.
    int chosen=first;
    int r=0,d=0;
    for(int l=ev.full^first;l;l&=l-1){
        int rank=ev.a[idx(l)]->r;
        d|=r&(1<<rank);r|=1<<rank;
    }
    for(int width=count(first)+1;width<=5;width++){
        int add=0;
        double value=18.;
        for(int m=ev.full^chosen;m;m&=m-1){
            int i=idx(m);
            const Card& c=*ev.a[i];
            double v=quality(c)+((d&(1<<c.r))?18.:0.);
            if(v>=value)continue;
            int k=-1;
            double z=ev.score(chosen|(1<<i),k);
            if(k==kind&&z>=score){value=v;add=1<<i;}
        }
        if(!add)break;
        chosen|=add;
    }
    return chosen;
}
}

extern "C" int two_hands(const int* cfg,const double* cards,const double* finishcards,
                 const double* after_discard,const double* const* tables,
                 int stock_size,int remaining,int trials,uint64_t seed,
                 double gap,int action,int kind,int face,double now,double* out){
    const int n=cfg[0];
    const bool discard=now<0;
    const int d0=int(discard);
    if(n<5||n>9||stock_size>100||remaining<0||remaining>3||d0>remaining||
       stock_size<5*(1+remaining)||trials<1||trials>4096||gap<=0||
       action<=0||action>=(1<<n)||count(action)>5||kind<0||kind>11||face<0||face>1)return -1;
    std::array<Card,110> first,last;
    for(int i=0;i<n+stock_size;i++){
        first[i]=Card(cards+14*i);
        last[i]=Card(finishcards+14*i);
    }
    int positions[10],deck[100];
    std::iota(deck,deck+stock_size,n);
    Rng rng{seed?seed:221553899ull};
    int firstcfg[13];
    std::copy(cfg,cfg+13,firstcfg);
    firstcfg[8]=1;
    Eval initial(firstcfg,after_discard),ev(cfg,tables[0]);
    double won=0,cap=0,instant=0;
    for(int rep=0;rep<trials;rep++){
        for(int i=0;i<5*(1+remaining);i++)std::swap(deck[i],deck[i+rng.next(stock_size-i)]);
        for(int i=0;i<n;i++)positions[i]=i;
        int offset=0;
        auto refill=[&](int mask){
            for(int l=mask;l;l&=l-1)positions[idx(l)]=deck[offset++];
        };
        int k=kind,f=face,play=action;
        double score=now;
        if(discard){
            refill(action);
            for(int i=0;i<n;i++)initial.a[i]=&first[positions[i]];
            score=initial.opt(play);
            if(score>=gap){instant++;won++;cap++;continue;}
            if(!play)continue;
            initial.score(play,k);
            f=0;
            for(int l=play;l;l&=l-1){
                auto &c=*initial.a[idx(l)];
                if(c.face&&c.ok&&(k!=1&&k!=2&&k!=3&&k!=7))f=1;
                if(c.face&&c.ok)for(int other=play^(l&-l);other;other&=other-1)
                    if(c.r==initial.a[idx(other)]->r)f=1;
            }
            play=width_for(initial,play,score,k);
        }
        refill(play);
        double goal=gap-score,best=0.;
        for(int used=d0;used<=remaining;used++){
            ev.late=tables[((used*12+k)*2+f)*2+int(count(play)==4)];
            for(int i=0;i<n;i++)ev.a[i]=&last[positions[i]];
            int take=0;
            best=ev.opt(take);
            if(best>=goal||used==remaining)break;
            int draw=extra_discards(ev,take,best,goal,5);
            if(!draw)break;
            refill(draw);
        }
        won+=best>=goal;
        cap+=min(1.,(score+best)/gap);
    }
    out[0]=won/trials;out[1]=cap/trials;out[2]=instant/trials;
    return trials;
}

// Search one public blind to settlement. No access to any actual future card.
// Each simulated action is chosen from the current hand before drawing again.
namespace {
struct Progress {
    int times[12]{};
    int consecutive=0, fours=0, pairs=0, runs=0;
    bool reset=false;
    void record(int kind,int face,int size){
        if(kind<0)return;
        times[kind]++;
        if(face){consecutive=0;reset=true;}else consecutive++;
        fours+=size==4;
        pairs+=kind==2||kind==6||kind==10;
        runs+=kind==4||kind==8;
    }
};
bool scored_face(Eval& ev,int mask,int kind) {
    for(int l=mask;l;l&=l-1){
        auto &c=*ev.a[idx(l)];
        if(!c.ok||!c.face)continue;
        if(ev.splash || (kind!=0&&kind!=1&&kind!=2&&kind!=3&&kind!=7))return true;
        int bigger=0, equal=0;
        for(int r=mask^(l&-l);r;r&=r-1){
            int rank=ev.a[idx(r)]->r;
            bigger+=rank>c.r;
            equal+=rank==c.r;
        }
        if(kind==0?!bigger:equal>0)return true;
    }
    return false;
}
// Prefer a hand that can be repeated under The Mouth. On The Eye, preserve
// common categories if a rarer one earns comparable points now.
double follow(Eval& ev,int &choice,int &kind,double goal,int left,int mode){
    double best=0.,utility=-1.;
    choice=0;kind=-1;
    const double repeat[]={1.,.96,.58,.34,.28,.39,.09,.025,.01,.01,.01,.01};
    for(int m=1;m<=ev.full;m++){
        int k=-1;
        double z=ev.score(m,k);
        if(z<=0||k<0)continue;
        double u=z;
        if(z>=goal)u=1e18+z;
        else if(left>1){
            if(mode==1)u*=1.+repeat[k]*(left-1);
            if(mode==2&&k<=1)u*=k==0?.78:.89;
        }
        if(u>utility){best=z;choice=m;kind=k;utility=u;}
    }
    return best;
}
int setup_draw(Eval& ev,int current,double score,double quota,int mode){
    // Preserve rank pairs towards a locked two pair. If aiming for a flush,
    // hold the longest matching suit. A failed play can still cycle cards.
    if(mode==1&&count(ev.allow)==1&&score<=0){
        int want=idx(ev.allow), hold=0;
        if(want==1||want==2||want==3||want==6||want==7||want==9){
            for(int i=0;i<ev.n;i++)for(int j=0;j<i;j++)
                if(ev.a[i]->r&&ev.a[i]->r==ev.a[j]->r)hold|=(1<<i)|(1<<j);
        }else if(want==5||want==8){
            for(int suit=1;suit<=8;suit*=2){
                int m=0;
                for(int i=0;i<ev.n;i++)if(ev.a[i]->s&suit)m|=1<<i;
                if(count(m)>count(hold))hold=m;
            }
        }else if(want==4){
            for(int high=5;high<=14;high++){
                int m=0,ranks=0;
                for(int i=0;i<ev.n;i++){
                    int r=ev.a[i]->r;
                    if(r==14&&high==5)r=1;
                    if(r&&r<=high&&r>high-5&&!(ranks&(1<<r))){ranks|=1<<r;m|=1<<i;}
                }
                if(count(m)>count(hold))hold=m;
            }
        }
        current=hold;
        if(hold)score=quota;
    }
    return extra_discards(ev,current,score,quota,5);
}
}

extern "C" int runout(const int *cfg,const double *cards,const double *last_cards,
                     const double *const *tables,const double *growth,
                     int pool,int hands,int discards,int mode,int trials,uint64_t seed,
                     double target,int action,int kind,int face,double now,double *out){
    int n=cfg[0];
    bool toss=now<0;
    if(n<5||n>9||pool>100||hands<2||hands>5||discards<0||discards>3||
       pool<5*(hands-1+discards)||mode<0||mode>2||trials<1||trials>4096||
       target<=0||action<=0||action>=(1<<n)||count(action)>5||kind<0||kind>11||
       face<0||face>1||(toss&&!discards)||(!toss&&!(cfg[7]&(1<<kind))))return -1;
    std::array<Card,110> early,last;
    for(int i=0;i<n+pool;i++){
        early[i]=Card(cards+14*i);
        last[i]=Card(last_cards+14*i);
    }
    int pos[9],deck[100];
    std::iota(deck,deck+pool,n);
    Rng rng{seed?seed:8121771ull};
    int c[13]; std::copy(cfg,cfg+13,c);
    c[8]=1;
    const int width=5*(hands-1+discards);
    double won=0.,cap=0.,spare=0.;
    for(int rep=0;rep<trials;rep++){
        for(int i=0;i<width;i++)std::swap(deck[i],deck[i+rng.next(pool-i)]);
        std::iota(pos,pos+n,0);
        int offset=0;
        auto fill=[&](int draw){
            for(int b=draw;b;b&=b-1)pos[idx(b)]=deck[offset++];
        };
        Progress line;
        int left=hands,used=0,allow=cfg[7];
        double goal=target,gr=growth[0];
        auto commit=[&](int k,bool faces,int size,double value){
            left--;
            goal-=value;
            if(k>=0){
                line.record(k,faces,size);
                if(mode==1)allow=1<<k;
                if(mode==2)allow&=~(1<<k);
                gr++;
            }
        };
        auto drop=[&](){gr=max(0.,gr-1.);used++;};
        if(toss)drop();
        else commit(kind,bool(face),count(action),now);
        fill(action);
        while(left>0&&goal>0){
            int tab=2*(used*2+(left==1));
            c[7]=allow;
            Eval ev(c,tables[tab]);
            ev.stride=9;
            ev.again=tables[tab+1];
            ev.played=line.times;
            ev.green=gr-growth[0];
            ev.bus=line.consecutive-(line.reset?growth[1]:0.);
            ev.trousers=line.pairs*2;
            ev.chips=4*growth[2]*line.fours+15*growth[3]*line.runs
                     -2*growth[4]*offset-growth[5]*min(growth[6],5.*(hands-left));
            auto &active=left==1?last:early;
            for(int i=0;i<n;i++)ev.a[i]=&active[pos[i]];
            int play=0,k=-1;
            double score=follow(ev,play,k,goal,left,mode);
            double quota=goal/left;
            bool improve=score<goal&&used<discards&&
                (!play||left==1||score<quota*(discards-used>=left?.97:.65)||
                 (mode==1&&count(allow)>1&&k>=3&&score<goal*.78));
            if(improve||!play){
                int draw=setup_draw(ev,play,score,quota,mode);
                if(draw&&used<discards){drop();fill(draw);continue;}
                if(!play){
                    if(!draw||left==1)break;
                    commit(-1,false,count(draw),0.);
                    fill(draw);
                    continue;
                }
            }
            bool faceplayed=scored_face(ev,play,k);
            if(left>1&&score<goal)play=width_for(ev,play,score,k);
            commit(k,faceplayed,count(play),score);
            if(left&&goal>0)fill(play);
        }
        won+=goal<=0;
        cap+=1.-max(0.,goal)/target;
        spare+=goal<=0?left:0;
    }
    out[0]=won/trials;
    out[1]=cap/trials;
    out[2]=spare/trials;
    return trials;
}

// Return each named hand's highest score on the same artificial draws at
// baseline, one and three extra levels. The caller supplies public upgrades.
// Leave one designated blue seal unplayed on marked surrogate draws.
extern "C" int study_levels(const int* cfg, const double *features, const double *late,
        const int *samples, const int *reserve, const int *increments, int size,
        int count_rows, double *out){
    const int width=cfg[0];
    if (width<1||width>11||size>100||size<width||count_rows<1||count_rows>2048||cfg[11]<0||cfg[11]>3) return -1;
    const int length=1440*(1+cfg[11]);
    std::array<Card,100> pool;
    for(int j=0;j<size;++j) pool[j]=Card(features+14*j);
    std::vector<double> one(late,late+length), three(late,late+length);
    for(int j=0;j<length;j+=5) {
        int k=(j/120)%12;
        for(int part=0;part<2;++part) {
            const int increment=increments[2*k+part];
            if(increment<0||increment>100) return -3;
            one[j+part]+=increment;
            three[j+part]+=3*increment;
        }
    }
    Eval normal(cfg,late), first(cfg,one.data()), stacked(cfg,three.data());
    for(int row=0;row<count_rows;++row) {
        double *scores=out+36*row;
        std::fill(scores,scores+36,0.);
        for(int k=0;k<width;++k){
            int id=samples[row*width+k];
            if(id<0||id>=size) return -2;
            normal.a[k]=first.a[k]=stacked.a[k]=&pool[id];
        }
        if (reserve[row]<0 || reserve[row]>normal.full) return -4;
        const int free=normal.full & (~reserve[row]);
        for(int mask=free;mask;mask=(mask-1)&free) {
            int k=-1;
            const double current=normal.score(mask,k);
            if(k<0 || current<=0) continue;
            int unused=-1;
            scores[k]=max(scores[k], current);
            scores[12+k]=max(scores[12+k], first.score(mask,unused));
            scores[24+k]=max(scores[24+k], stacked.score(mask,unused));
        }
    }
    return count_rows;
}
