// Teste do microfone da placa (codec ES8311 via I2C 7/8 e I2S 9-13). Nao faz parte do prototipo final.
#include <Wire.h>
#include <ESP_I2S.h>
const int SDA_P=7, SCL_P=8, MCLK_P=13, BCLK_P=12, WS_P=10, DOUT_P=9, DIN_P=11, PA_P=53;
uint8_t ADDR=0x18;
I2SClass i2s;
bool w(uint8_t r,uint8_t v){ Wire.beginTransmission(ADDR); Wire.write(r); Wire.write(v); return Wire.endTransmission()==0; }
void codec(){
  w(0x44,0x08); w(0x44,0x08);
  w(0x01,0x30); w(0x02,0x00); w(0x03,0x10); w(0x16,0x24); w(0x04,0x10); w(0x05,0x00); w(0x0B,0x00); w(0x0C,0x00); w(0x10,0x1F); w(0x11,0x7F);
  w(0x00,0x80); delay(20);
  w(0x01,0x3F); w(0x02,0x00); w(0x03,0x10); w(0x04,0x10); w(0x05,0x00); w(0x06,0x03);
  w(0x07,0x00); w(0x08,0xFF);
  w(0x09,0x0C); w(0x0A,0x0C);
  w(0x0B,0x00); w(0x0C,0x00);
  w(0x0D,0x01); w(0x0E,0x02); w(0x12,0x00); w(0x13,0x10);
  w(0x14,0x1A); w(0x16,0x24); w(0x17,0xBF); w(0x1C,0x6A); w(0x37,0x08);
}
void setup(){
  Serial.begin(460800); delay(1500);
  Serial.println("#MIC inicio");
  pinMode(PA_P,OUTPUT); digitalWrite(PA_P,LOW);
  Wire.begin(SDA_P,SCL_P);
  for(uint8_t a=1;a<127;a++){ Wire.beginTransmission(a); if(Wire.endTransmission()==0) Serial.printf("I2C achou 0x%02X\n",a); }
  i2s.setPins(BCLK_P,WS_P,DOUT_P,DIN_P,MCLK_P);
  if(!i2s.begin(I2S_MODE_STD,16000,I2S_DATA_BIT_WIDTH_16BIT,I2S_SLOT_MODE_STEREO,I2S_STD_SLOT_BOTH)){ Serial.println("ERRO i2s.begin"); }
  codec();
  Wire.beginTransmission(ADDR); Wire.write(0xFD); Wire.endTransmission(false); Wire.requestFrom((int)ADDR,2);
  int id1=Wire.read(), id2=Wire.read(); Serial.printf("codec id=0x%02X 0x%02X (esperado 0x83 0x11)\n",id1,id2);
  Serial.println("#MIC colunas: t_ms,rmsL,picoL,rmsR,picoR");
}
void loop(){
  int16_t b[320];
  size_t n=i2s.readBytes((char*)b,sizeof(b));
  int m=n/2; if(m<2) return;
  long long sL=0,sR=0; int pL=0,pR=0,cnt=0;
  for(int i=0;i+1<m;i+=2){ int l=b[i], r=b[i+1]; sL+=(long long)l*l; sR+=(long long)r*r; if(abs(l)>pL)pL=abs(l); if(abs(r)>pR)pR=abs(r); cnt++; }
  Serial.printf("%lu,%d,%d,%d,%d\n",(unsigned long)millis(),(int)sqrt((double)sL/cnt),pL,(int)sqrt((double)sR/cnt),pR);
}
