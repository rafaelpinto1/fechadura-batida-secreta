// Buzzer ativo: bipes no GPIO20. Nao faz parte do prototipo final.
const int PBUZ = 20;
void setup(){ Serial.begin(115200); pinMode(PBUZ, OUTPUT); digitalWrite(PBUZ, LOW); delay(500); }
void loop(){
  Serial.println("BIPE"); digitalWrite(PBUZ,HIGH); delay(500); digitalWrite(PBUZ,LOW); delay(1500);
}
