// R34. Draw blinds from the publicly reconstructed multiset only. Each offer
// receives the same shuffled indices. No engine, OS randomness or save access.
// The upstream frozen, project-owned fast score kernel is an include dependency.
#include "drawcalc.cpp"
extern "C" int blind34(const int *cfg,const double *cards,const double *last_cards,
  const double* const* tables,const double* growth,int total,int hands,int discards,
  int mode,int reps,uint64_t salt,double target,int flags,double* out) {
  int n=cfg[0];
  if (n<1 || n>11 || total<n || total>100 || hands<1 || hands>14 ||
      discards<0 || discards>9 || mode<0 || mode>2 || reps<1 || reps>512 || !(target>0)) return -1;
  std::array<Card,100> early,last;
  for(int i=0;i<total;i++){early[i]=Card(cards+14*i);last[i]=Card(last_cards+14*i);}
  int cfg2[13];std::copy(cfg,cfg+13,cfg2);cfg2[1]=0;cfg2[8]=1;
  int deck[100],pos[11];Rng rnd{salt?salt:1453391ull};
  for(int j=0;j<reps;j++) {
    std::iota(deck,deck+total,0);
    for(int i=0;i<total-1;i++)std::swap(deck[i],deck[i+rnd.next(total-i)]);
    std::copy(deck,deck+n,pos);
    int used=0,at=n,remaining=hands,allow=cfg[7],firstkind=-1;
    double sc=0,initial=0,peak=0,green=growth[0];Progress line;
    auto fill=[&](int mask){
      if(count(mask)>total-at)return false;
      for(int t=mask;t;t&=t-1)pos[idx(t)]=deck[at++];
      return true;
    };
    // A conservative blind opening for The House, with no observation of covered ranks.
    if((flags&1) && discards>0 && n<=discards*5) {
      for(int i=0;i<n;i+=5){if(!fill(((1<<min(5,n-i))-1)<<i))break;
        used++;green=max(0.,green-1);}
    }
    while(remaining>0 && sc<target) {
      int tab=4*used+2*(remaining==1);cfg2[7]=allow;
      Eval e(cfg2,tables[tab]);e.stride=9;e.again=tables[tab+1];e.played=line.times;
      e.green=green-growth[0];e.bus=line.consecutive-(line.reset?growth[1]:0.);
      e.trousers=2*line.pairs;
      e.chips=4*growth[2]*line.fours + 15*growth[3]*line.runs - 2*growth[4]*(at-n)
             -growth[5]*min(growth[6],5.*(hands-remaining));
      auto &src=remaining==1?last:early;
      for(int k=0;k<n;k++)e.a[k]=&src[pos[k]];
      int play=0,kind=-1;double gap=target-sc,quota=gap/remaining;
      double val=follow(e,play,kind,gap,remaining,mode);
      if(!std::isfinite(val))return -2;
      if(used<discards && val<gap && (!play || remaining==1 ||
           val<quota*((discards-used)>=remaining?.99:.77) ||
           (mode==1 && count(allow)>1 && kind>=3 && val<.8*gap))) {
        int draw=setup_draw(e,play,val,quota,mode);
        if(draw && count(draw)<=5 && fill(draw)){used++;green=max(0.,green-1);continue;}
      }
      if(!play||kind<0)break;
      if(firstkind<0){firstkind=kind;initial=val;}
      bool face=scored_face(e,play,kind);
      if(remaining>1 && val<gap)play=width_for(e,play,val,kind);
      line.record(kind,face,count(play));green+=1;
      if(mode==1)allow=1<<kind;
      if(mode==2)allow&=~(1<<kind);
      --remaining;sc+=val;peak=max(peak,val);
      if(!remaining||sc>=target||!fill(play))break;
    }
    out[6*j]=sc;out[6*j+1]=remaining;out[6*j+2]=used;out[6*j+3]=initial;
    out[6*j+4]=firstkind;out[6*j+5]=peak;
  }
  return reps;
}
