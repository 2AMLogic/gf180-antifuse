module antifuse_digital_top (bd_detect,
    busy,
    clk,
    cs_n,
    miso,
    miso_oe,
    mosi,
    prog_en,
    pump_en,
    pump_ready,
    read_en,
    rst_n,
    sclk,
    sense_in,
    col_onehot,
    col_sel,
    row_onehot,
    row_sel);
 input bd_detect;
 output busy;
 input clk;
 input cs_n;
 output miso;
 output miso_oe;
 input mosi;
 output prog_en;
 output pump_en;
 input pump_ready;
 output read_en;
 input rst_n;
 input sclk;
 input sense_in;
 output [2:0] col_onehot;
 output [1:0] col_sel;
 output [2:0] row_onehot;
 output [1:0] row_sel;

 wire dec_en;
 wire net12;
 wire net13;
 wire \u_col_dec/_0_ ;
 wire \u_col_dec/_1_ ;
 wire \u_regs/_0000_ ;
 wire \u_regs/_0001_ ;
 wire \u_regs/_0002_ ;
 wire \u_regs/_0003_ ;
 wire \u_regs/_0004_ ;
 wire \u_regs/_0005_ ;
 wire \u_regs/_0006_ ;
 wire \u_regs/_0007_ ;
 wire \u_regs/_0008_ ;
 wire \u_regs/_0009_ ;
 wire \u_regs/_0010_ ;
 wire \u_regs/_0011_ ;
 wire \u_regs/_0012_ ;
 wire \u_regs/_0013_ ;
 wire \u_regs/_0014_ ;
 wire \u_regs/_0015_ ;
 wire \u_regs/_0016_ ;
 wire \u_regs/_0017_ ;
 wire \u_regs/_0018_ ;
 wire \u_regs/_0019_ ;
 wire \u_regs/_0020_ ;
 wire \u_regs/_0021_ ;
 wire \u_regs/_0022_ ;
 wire \u_regs/_0023_ ;
 wire \u_regs/_0024_ ;
 wire \u_regs/_0025_ ;
 wire \u_regs/_0026_ ;
 wire \u_regs/_0027_ ;
 wire \u_regs/_0028_ ;
 wire \u_regs/_0029_ ;
 wire \u_regs/_0030_ ;
 wire \u_regs/_0031_ ;
 wire \u_regs/_0032_ ;
 wire \u_regs/_0033_ ;
 wire \u_regs/_0034_ ;
 wire \u_regs/_0035_ ;
 wire \u_regs/_0036_ ;
 wire \u_regs/_0037_ ;
 wire \u_regs/_0038_ ;
 wire \u_regs/_0039_ ;
 wire \u_regs/_0040_ ;
 wire \u_regs/_0041_ ;
 wire \u_regs/_0042_ ;
 wire \u_regs/_0043_ ;
 wire \u_regs/_0044_ ;
 wire \u_regs/_0045_ ;
 wire \u_regs/_0046_ ;
 wire \u_regs/_0047_ ;
 wire \u_regs/_0048_ ;
 wire \u_regs/_0049_ ;
 wire \u_regs/_0050_ ;
 wire \u_regs/_0051_ ;
 wire \u_regs/_0052_ ;
 wire \u_regs/_0053_ ;
 wire \u_regs/_0054_ ;
 wire \u_regs/_0055_ ;
 wire \u_regs/_0056_ ;
 wire \u_regs/_0057_ ;
 wire \u_regs/_0058_ ;
 wire \u_regs/_0059_ ;
 wire \u_regs/_0060_ ;
 wire \u_regs/_0061_ ;
 wire \u_regs/_0062_ ;
 wire \u_regs/_0063_ ;
 wire \u_regs/_0064_ ;
 wire \u_regs/_0065_ ;
 wire \u_regs/_0066_ ;
 wire \u_regs/_0067_ ;
 wire \u_regs/_0068_ ;
 wire \u_regs/_0069_ ;
 wire \u_regs/_0070_ ;
 wire \u_regs/_0071_ ;
 wire \u_regs/_0072_ ;
 wire \u_regs/_0073_ ;
 wire \u_regs/_0074_ ;
 wire \u_regs/_0075_ ;
 wire \u_regs/_0076_ ;
 wire \u_regs/_0077_ ;
 wire \u_regs/_0078_ ;
 wire \u_regs/_0079_ ;
 wire \u_regs/_0080_ ;
 wire \u_regs/_0081_ ;
 wire \u_regs/_0082_ ;
 wire \u_regs/_0083_ ;
 wire \u_regs/_0084_ ;
 wire \u_regs/_0085_ ;
 wire \u_regs/_0086_ ;
 wire \u_regs/_0087_ ;
 wire \u_regs/_0088_ ;
 wire \u_regs/_0089_ ;
 wire \u_regs/_0090_ ;
 wire \u_regs/_0091_ ;
 wire \u_regs/_0092_ ;
 wire \u_regs/_0093_ ;
 wire \u_regs/_0094_ ;
 wire \u_regs/_0095_ ;
 wire \u_regs/_0096_ ;
 wire \u_regs/_0097_ ;
 wire \u_regs/_0098_ ;
 wire \u_regs/_0099_ ;
 wire \u_regs/_0100_ ;
 wire \u_regs/_0101_ ;
 wire \u_regs/_0102_ ;
 wire \u_regs/_0103_ ;
 wire \u_regs/_0104_ ;
 wire \u_regs/_0105_ ;
 wire \u_regs/_0106_ ;
 wire \u_regs/_0107_ ;
 wire \u_regs/_0108_ ;
 wire \u_regs/_0109_ ;
 wire \u_regs/_0110_ ;
 wire \u_regs/_0111_ ;
 wire \u_regs/_0112_ ;
 wire \u_regs/_0113_ ;
 wire \u_regs/_0114_ ;
 wire \u_regs/_0115_ ;
 wire \u_regs/_0116_ ;
 wire \u_regs/_0117_ ;
 wire \u_regs/_0118_ ;
 wire \u_regs/_0119_ ;
 wire \u_regs/_0120_ ;
 wire \u_regs/_0121_ ;
 wire \u_regs/_0122_ ;
 wire \u_regs/_0123_ ;
 wire \u_regs/_0124_ ;
 wire \u_regs/_0125_ ;
 wire \u_regs/_0126_ ;
 wire \u_regs/_0127_ ;
 wire \u_regs/_0128_ ;
 wire \u_regs/_0129_ ;
 wire \u_regs/_0130_ ;
 wire \u_regs/_0131_ ;
 wire \u_regs/_0132_ ;
 wire \u_regs/_0133_ ;
 wire \u_regs/_0134_ ;
 wire \u_regs/_0135_ ;
 wire \u_regs/_0136_ ;
 wire \u_regs/_0137_ ;
 wire \u_regs/_0138_ ;
 wire \u_regs/_0139_ ;
 wire \u_regs/_0140_ ;
 wire \u_regs/_0141_ ;
 wire \u_regs/_0142_ ;
 wire \u_regs/_0143_ ;
 wire \u_regs/_0144_ ;
 wire \u_regs/_0145_ ;
 wire \u_regs/_0146_ ;
 wire \u_regs/_0147_ ;
 wire \u_regs/_0148_ ;
 wire \u_regs/net44 ;
 wire \u_regs/_0150_ ;
 wire \u_regs/_0151_ ;
 wire \u_regs/_0152_ ;
 wire \u_regs/_0153_ ;
 wire \u_regs/_0154_ ;
 wire \u_regs/_0155_ ;
 wire \u_regs/_0156_ ;
 wire \u_regs/_0157_ ;
 wire \u_regs/_0158_ ;
 wire \u_regs/_0159_ ;
 wire \u_regs/net20 ;
 wire \u_regs/_0161_ ;
 wire \u_regs/_0162_ ;
 wire \u_regs/_0163_ ;
 wire \u_regs/_0164_ ;
 wire \u_regs/_0165_ ;
 wire \u_regs/_0166_ ;
 wire \u_regs/net43 ;
 wire \u_regs/net42 ;
 wire \u_regs/_0169_ ;
 wire \u_regs/_0170_ ;
 wire \u_regs/_0171_ ;
 wire \u_regs/_0172_ ;
 wire \u_regs/_0173_ ;
 wire \u_regs/_0174_ ;
 wire \u_regs/_0175_ ;
 wire \u_regs/_0176_ ;
 wire \u_regs/_0177_ ;
 wire \u_regs/_0178_ ;
 wire \u_regs/_0179_ ;
 wire \u_regs/_0180_ ;
 wire \u_regs/_0181_ ;
 wire \u_regs/_0182_ ;
 wire \u_regs/_0183_ ;
 wire \u_regs/_0184_ ;
 wire \u_regs/_0185_ ;
 wire \u_regs/_0186_ ;
 wire \u_regs/_0187_ ;
 wire \u_regs/_0188_ ;
 wire \u_regs/_0189_ ;
 wire \u_regs/_0190_ ;
 wire \u_regs/_0191_ ;
 wire \u_regs/_0192_ ;
 wire \u_regs/_0193_ ;
 wire \u_regs/_0194_ ;
 wire \u_regs/_0195_ ;
 wire \u_regs/_0196_ ;
 wire \u_regs/_0197_ ;
 wire \u_regs/_0198_ ;
 wire \u_regs/_0199_ ;
 wire \u_regs/_0200_ ;
 wire \u_regs/_0201_ ;
 wire \u_regs/_0202_ ;
 wire \u_regs/_0203_ ;
 wire \u_regs/_0204_ ;
 wire \u_regs/_0205_ ;
 wire \u_regs/_0206_ ;
 wire \u_regs/_0207_ ;
 wire \u_regs/_0208_ ;
 wire \u_regs/_0209_ ;
 wire \u_regs/_0210_ ;
 wire \u_regs/_0211_ ;
 wire \u_regs/_0212_ ;
 wire \u_regs/_0213_ ;
 wire \u_regs/_0214_ ;
 wire \u_regs/_0215_ ;
 wire \u_regs/_0216_ ;
 wire \u_regs/_0217_ ;
 wire \u_regs/_0218_ ;
 wire \u_regs/_0219_ ;
 wire \u_regs/_0220_ ;
 wire \u_regs/_0221_ ;
 wire \u_regs/_0222_ ;
 wire \u_regs/_0223_ ;
 wire \u_regs/_0224_ ;
 wire \u_regs/_0225_ ;
 wire \u_regs/_0226_ ;
 wire \u_regs/_0227_ ;
 wire \u_regs/_0228_ ;
 wire \u_regs/_0229_ ;
 wire \u_regs/_0230_ ;
 wire \u_regs/_0231_ ;
 wire \u_regs/_0232_ ;
 wire \u_regs/_0233_ ;
 wire \u_regs/_0234_ ;
 wire \u_regs/_0235_ ;
 wire \u_regs/_0236_ ;
 wire \u_regs/_0237_ ;
 wire \u_regs/net28 ;
 wire \u_regs/_0239_ ;
 wire \u_regs/_0240_ ;
 wire \u_regs/_0241_ ;
 wire \u_regs/_0242_ ;
 wire \u_regs/_0243_ ;
 wire \u_regs/_0244_ ;
 wire \u_regs/_0245_ ;
 wire \u_regs/_0246_ ;
 wire \u_regs/_0247_ ;
 wire \u_regs/net34 ;
 wire \u_regs/_0249_ ;
 wire \u_regs/net41 ;
 wire \u_regs/_0251_ ;
 wire \u_regs/_0252_ ;
 wire \u_regs/_0253_ ;
 wire \u_regs/_0254_ ;
 wire \u_regs/_0255_ ;
 wire \u_regs/_0256_ ;
 wire \u_regs/_0257_ ;
 wire \u_regs/_0258_ ;
 wire \u_regs/_0259_ ;
 wire \u_regs/_0260_ ;
 wire \u_regs/_0261_ ;
 wire \u_regs/_0262_ ;
 wire \u_regs/_0263_ ;
 wire \u_regs/_0264_ ;
 wire \u_regs/_0265_ ;
 wire \u_regs/_0266_ ;
 wire \u_regs/_0267_ ;
 wire \u_regs/_0268_ ;
 wire \u_regs/_0269_ ;
 wire \u_regs/_0270_ ;
 wire \u_regs/_0271_ ;
 wire \u_regs/_0272_ ;
 wire \u_regs/_0273_ ;
 wire \u_regs/_0274_ ;
 wire \u_regs/_0275_ ;
 wire \u_regs/_0276_ ;
 wire \u_regs/_0277_ ;
 wire \u_regs/_0278_ ;
 wire \u_regs/_0279_ ;
 wire \u_regs/_0280_ ;
 wire \u_regs/_0281_ ;
 wire \u_regs/net23 ;
 wire \u_regs/_0283_ ;
 wire \u_regs/_0284_ ;
 wire \u_regs/_0285_ ;
 wire \u_regs/net24 ;
 wire \u_regs/_0287_ ;
 wire \u_regs/_0288_ ;
 wire \u_regs/_0289_ ;
 wire \u_regs/_0290_ ;
 wire \u_regs/_0291_ ;
 wire \u_regs/_0292_ ;
 wire \u_regs/_0293_ ;
 wire \u_regs/_0294_ ;
 wire \u_regs/_0295_ ;
 wire \u_regs/net27 ;
 wire \u_regs/_0297_ ;
 wire \u_regs/_0298_ ;
 wire \u_regs/_0299_ ;
 wire \u_regs/_0300_ ;
 wire \u_regs/_0301_ ;
 wire \u_regs/_0302_ ;
 wire \u_regs/_0303_ ;
 wire \u_regs/_0304_ ;
 wire \u_regs/_0305_ ;
 wire \u_regs/_0306_ ;
 wire \u_regs/_0307_ ;
 wire \u_regs/_0308_ ;
 wire \u_regs/_0309_ ;
 wire \u_regs/_0310_ ;
 wire \u_regs/_0311_ ;
 wire \u_regs/_0312_ ;
 wire \u_regs/_0313_ ;
 wire \u_regs/_0314_ ;
 wire \u_regs/_0315_ ;
 wire \u_regs/_0316_ ;
 wire \u_regs/_0317_ ;
 wire \u_regs/_0318_ ;
 wire \u_regs/_0319_ ;
 wire \u_regs/_0320_ ;
 wire \u_regs/_0321_ ;
 wire \u_regs/_0322_ ;
 wire \u_regs/_0323_ ;
 wire \u_regs/net26 ;
 wire \u_regs/net22 ;
 wire \u_regs/_0326_ ;
 wire \u_regs/_0327_ ;
 wire \u_regs/_0328_ ;
 wire \u_regs/_0329_ ;
 wire \u_regs/_0330_ ;
 wire \u_regs/_0331_ ;
 wire \u_regs/_0332_ ;
 wire \u_regs/_0333_ ;
 wire \u_regs/_0334_ ;
 wire \u_regs/_0335_ ;
 wire \u_regs/_0336_ ;
 wire \u_regs/_0337_ ;
 wire \u_regs/_0338_ ;
 wire \u_regs/_0339_ ;
 wire \u_regs/_0340_ ;
 wire \u_regs/_0341_ ;
 wire \u_regs/_0342_ ;
 wire \u_regs/_0343_ ;
 wire \u_regs/_0344_ ;
 wire \u_regs/_0345_ ;
 wire \u_regs/_0346_ ;
 wire \u_regs/_0347_ ;
 wire \u_regs/_0348_ ;
 wire \u_regs/_0349_ ;
 wire \u_regs/_0350_ ;
 wire \u_regs/_0351_ ;
 wire \u_regs/_0352_ ;
 wire \u_regs/_0353_ ;
 wire \u_regs/_0354_ ;
 wire \u_regs/_0355_ ;
 wire \u_regs/_0356_ ;
 wire \u_regs/_0357_ ;
 wire \u_regs/_0358_ ;
 wire \u_regs/_0359_ ;
 wire \u_regs/_0360_ ;
 wire \u_regs/_0361_ ;
 wire \u_regs/_0362_ ;
 wire \u_regs/_0363_ ;
 wire \u_regs/_0364_ ;
 wire \u_regs/_0365_ ;
 wire \u_regs/_0366_ ;
 wire \u_regs/_0367_ ;
 wire \u_regs/_0368_ ;
 wire \u_regs/_0369_ ;
 wire \u_regs/_0370_ ;
 wire \u_regs/_0371_ ;
 wire \u_regs/_0372_ ;
 wire \u_regs/_0373_ ;
 wire \u_regs/_0374_ ;
 wire \u_regs/_0375_ ;
 wire \u_regs/_0376_ ;
 wire \u_regs/_0377_ ;
 wire \u_regs/_0378_ ;
 wire \u_regs/_0379_ ;
 wire \u_regs/_0380_ ;
 wire \u_regs/_0381_ ;
 wire \u_regs/_0382_ ;
 wire \u_regs/_0383_ ;
 wire \u_regs/_0384_ ;
 wire \u_regs/_0385_ ;
 wire \u_regs/_0386_ ;
 wire \u_regs/_0387_ ;
 wire \u_regs/_0388_ ;
 wire \u_regs/_0389_ ;
 wire \u_regs/_0390_ ;
 wire \u_regs/_0391_ ;
 wire \u_regs/_0392_ ;
 wire \u_regs/_0393_ ;
 wire \u_regs/_0394_ ;
 wire \u_regs/_0395_ ;
 wire \u_regs/_0396_ ;
 wire \u_regs/_0397_ ;
 wire \u_regs/_0398_ ;
 wire \u_regs/_0399_ ;
 wire \u_regs/_0400_ ;
 wire \u_regs/_0401_ ;
 wire \u_regs/_0402_ ;
 wire \u_regs/_0403_ ;
 wire \u_regs/_0404_ ;
 wire \u_regs/_0405_ ;
 wire \u_regs/_0406_ ;
 wire \u_regs/_0407_ ;
 wire \u_regs/_0408_ ;
 wire \u_regs/_0409_ ;
 wire \u_regs/_0410_ ;
 wire \u_regs/_0411_ ;
 wire \u_regs/_0412_ ;
 wire \u_regs/_0413_ ;
 wire \u_regs/_0414_ ;
 wire \u_regs/_0415_ ;
 wire \u_regs/_0416_ ;
 wire \u_regs/_0417_ ;
 wire \u_regs/_0418_ ;
 wire \u_regs/_0419_ ;
 wire \u_regs/_0420_ ;
 wire \u_regs/_0421_ ;
 wire \u_regs/_0422_ ;
 wire \u_regs/_0423_ ;
 wire \u_regs/_0424_ ;
 wire \u_regs/_0425_ ;
 wire \u_regs/_0426_ ;
 wire \u_regs/_0427_ ;
 wire \u_regs/net40 ;
 wire \u_regs/_0429_ ;
 wire \u_regs/_0430_ ;
 wire \u_regs/_0431_ ;
 wire \u_regs/_0432_ ;
 wire \u_regs/_0433_ ;
 wire \u_regs/_0434_ ;
 wire \u_regs/_0435_ ;
 wire \u_regs/_0436_ ;
 wire \u_regs/_0437_ ;
 wire \u_regs/_0438_ ;
 wire \u_regs/_0439_ ;
 wire \u_regs/_0440_ ;
 wire \u_regs/_0441_ ;
 wire \u_regs/_0442_ ;
 wire \u_regs/_0443_ ;
 wire \u_regs/_0444_ ;
 wire \u_regs/_0445_ ;
 wire \u_regs/_0446_ ;
 wire \u_regs/_0447_ ;
 wire \u_regs/_0448_ ;
 wire \u_regs/_0449_ ;
 wire \u_regs/_0450_ ;
 wire \u_regs/_0451_ ;
 wire \u_regs/_0452_ ;
 wire \u_regs/_0453_ ;
 wire \u_regs/_0454_ ;
 wire \u_regs/_0455_ ;
 wire \u_regs/net21 ;
 wire \u_regs/_0457_ ;
 wire \u_regs/_0458_ ;
 wire \u_regs/_0459_ ;
 wire \u_regs/_0460_ ;
 wire \u_regs/_0461_ ;
 wire \u_regs/_0462_ ;
 wire \u_regs/_0463_ ;
 wire \u_regs/_0464_ ;
 wire \u_regs/_0465_ ;
 wire \u_regs/_0466_ ;
 wire \u_regs/_0467_ ;
 wire \u_regs/_0468_ ;
 wire \u_regs/_0469_ ;
 wire \u_regs/_0470_ ;
 wire \u_regs/_0471_ ;
 wire \u_regs/_0472_ ;
 wire \u_regs/_0473_ ;
 wire \u_regs/_0474_ ;
 wire \u_regs/_0475_ ;
 wire \u_regs/_0476_ ;
 wire \u_regs/_0477_ ;
 wire \u_regs/_0478_ ;
 wire \u_regs/_0479_ ;
 wire \u_regs/_0480_ ;
 wire \u_regs/net30 ;
 wire \u_regs/_0482_ ;
 wire \u_regs/_0483_ ;
 wire \u_regs/_0484_ ;
 wire \u_regs/_0485_ ;
 wire \u_regs/_0486_ ;
 wire \u_regs/_0487_ ;
 wire \u_regs/_0488_ ;
 wire \u_regs/_0489_ ;
 wire \u_regs/_0490_ ;
 wire \u_regs/_0491_ ;
 wire \u_regs/_0492_ ;
 wire \u_regs/_0493_ ;
 wire \u_regs/_0494_ ;
 wire \u_regs/_0495_ ;
 wire \u_regs/_0496_ ;
 wire \u_regs/_0497_ ;
 wire \u_regs/_0498_ ;
 wire \u_regs/_0499_ ;
 wire \u_regs/_0500_ ;
 wire \u_regs/_0501_ ;
 wire \u_regs/_0502_ ;
 wire \u_regs/_0503_ ;
 wire \u_regs/_0504_ ;
 wire \u_regs/_0505_ ;
 wire \u_regs/_0506_ ;
 wire \u_regs/_0507_ ;
 wire \u_regs/_0508_ ;
 wire \u_regs/_0509_ ;
 wire \u_regs/_0510_ ;
 wire \u_regs/_0511_ ;
 wire \u_regs/_0512_ ;
 wire \u_regs/_0513_ ;
 wire \u_regs/_0514_ ;
 wire \u_regs/_0515_ ;
 wire \u_regs/_0516_ ;
 wire \u_regs/_0517_ ;
 wire \u_regs/_0518_ ;
 wire \u_regs/_0519_ ;
 wire \u_regs/_0520_ ;
 wire \u_regs/_0521_ ;
 wire \u_regs/_0522_ ;
 wire \u_regs/_0523_ ;
 wire \u_regs/_0524_ ;
 wire \u_regs/_0525_ ;
 wire \u_regs/_0526_ ;
 wire \u_regs/_0527_ ;
 wire \u_regs/_0528_ ;
 wire \u_regs/_0529_ ;
 wire \u_regs/_0530_ ;
 wire \u_regs/_0531_ ;
 wire \u_regs/_0532_ ;
 wire \u_regs/_0533_ ;
 wire \u_regs/_0534_ ;
 wire \u_regs/_0535_ ;
 wire \u_regs/_0536_ ;
 wire \u_regs/_0537_ ;
 wire \u_regs/_0538_ ;
 wire \u_regs/_0539_ ;
 wire \u_regs/_0540_ ;
 wire \u_regs/_0541_ ;
 wire \u_regs/_0542_ ;
 wire \u_regs/_0543_ ;
 wire \u_regs/_0544_ ;
 wire \u_regs/_0545_ ;
 wire \u_regs/_0546_ ;
 wire \u_regs/_0547_ ;
 wire \u_regs/_0548_ ;
 wire \u_regs/_0549_ ;
 wire \u_regs/_0550_ ;
 wire \u_regs/net29 ;
 wire \u_regs/_0552_ ;
 wire \u_regs/_0553_ ;
 wire \u_regs/_0554_ ;
 wire \u_regs/_0555_ ;
 wire \u_regs/_0556_ ;
 wire \u_regs/_0557_ ;
 wire \u_regs/_0558_ ;
 wire \u_regs/_0559_ ;
 wire \u_regs/_0560_ ;
 wire \u_regs/_0561_ ;
 wire \u_regs/_0562_ ;
 wire \u_regs/_0563_ ;
 wire \u_regs/_0564_ ;
 wire \u_regs/_0565_ ;
 wire \u_regs/_0566_ ;
 wire \u_regs/_0567_ ;
 wire \u_regs/_0568_ ;
 wire \u_regs/_0569_ ;
 wire \u_regs/_0570_ ;
 wire \u_regs/_0571_ ;
 wire \u_regs/_0572_ ;
 wire \u_regs/_0573_ ;
 wire \u_regs/_0574_ ;
 wire \u_regs/_0575_ ;
 wire \u_regs/_0576_ ;
 wire \u_regs/_0577_ ;
 wire \u_regs/_0578_ ;
 wire \u_regs/_0579_ ;
 wire \u_regs/_0580_ ;
 wire \u_regs/_0581_ ;
 wire \u_regs/_0582_ ;
 wire \u_regs/_0583_ ;
 wire \u_regs/_0584_ ;
 wire \u_regs/_0585_ ;
 wire \u_regs/_0586_ ;
 wire \u_regs/_0587_ ;
 wire \u_regs/_0588_ ;
 wire \u_regs/_0589_ ;
 wire \u_regs/_0590_ ;
 wire \u_regs/_0591_ ;
 wire \u_regs/_0592_ ;
 wire \u_regs/_0593_ ;
 wire \u_regs/_0594_ ;
 wire \u_regs/_0595_ ;
 wire \u_regs/_0596_ ;
 wire \u_regs/_0597_ ;
 wire \u_regs/_0598_ ;
 wire \u_regs/_0599_ ;
 wire \u_regs/_0600_ ;
 wire \u_regs/_0601_ ;
 wire \u_regs/_0602_ ;
 wire \u_regs/_0603_ ;
 wire \u_regs/_0604_ ;
 wire \u_regs/_0605_ ;
 wire \u_regs/_0606_ ;
 wire \u_regs/_0607_ ;
 wire \u_regs/_0608_ ;
 wire \u_regs/_0609_ ;
 wire \u_regs/_0610_ ;
 wire \u_regs/_0611_ ;
 wire \u_regs/_0612_ ;
 wire \u_regs/bd_1 ;
 wire \u_regs/bd_2 ;
 wire \u_regs/cs_1 ;
 wire \u_regs/cs_2 ;
 wire \u_regs/cs_d ;
 wire \u_regs/miso_r ;
 wire \u_regs/mosi_1 ;
 wire \u_regs/mosi_2 ;
 wire \u_regs/perr ;
 wire \u_regs/prog_done ;
 wire \u_regs/rd_busy ;
 wire \u_regs/rdata ;
 wire \u_regs/read_valid ;
 wire \u_regs/rs1 ;
 wire \u_regs/rst_s ;
 wire \u_regs/sck_1 ;
 wire \u_regs/sck_2 ;
 wire \u_regs/sck_d ;
 wire \u_regs/sns_1 ;
 wire \u_regs/sns_2 ;
 wire \u_regs/ttb_cens ;
 wire \u_regs/ttb_det ;
 wire \u_regs/ttb_drain ;
 wire \u_regs/ttb_en ;
 wire \u_regs/ttb_end_det ;
 wire \u_regs/ttb_first ;
 wire \u_regs/ttb_lat ;
 wire \u_regs/ttb_run ;
 wire \u_row_dec/_0_ ;
 wire \u_row_dec/_1_ ;
 wire \u_regs/net39 ;
 wire pump_en33;
 wire \u_regs/net31 ;
 wire \u_regs/net25 ;
 wire prog_en32;
 wire \u_regs/net35 ;
 wire \u_regs/net36 ;
 wire \u_regs/net37 ;
 wire \u_regs/net38 ;
 wire clknet_0_clk;
 wire clknet_4_0_0_clk;
 wire clknet_4_1_0_clk;
 wire clknet_4_2_0_clk;
 wire clknet_4_3_0_clk;
 wire clknet_4_4_0_clk;
 wire clknet_4_5_0_clk;
 wire clknet_4_6_0_clk;
 wire clknet_4_7_0_clk;
 wire clknet_4_8_0_clk;
 wire clknet_4_9_0_clk;
 wire clknet_4_10_0_clk;
 wire clknet_4_11_0_clk;
 wire clknet_4_12_0_clk;
 wire clknet_4_13_0_clk;
 wire clknet_4_14_0_clk;
 wire clknet_4_15_0_clk;
 wire [12:0] \u_regs/arm_cnt ;
 wire [4:0] \u_regs/bitcnt ;
 wire [7:0] \u_regs/cmd ;
 wire [7:0] \u_regs/dat ;
 wire [15:0] \u_regs/pw_cnt ;
 wire [15:0] \u_regs/pw_r ;
 wire [7:0] \u_regs/rd_byte ;
 wire [7:0] \u_regs/rd_cnt ;
 wire [16:0] \u_regs/ttb_cnt ;
 wire [15:0] \u_regs/ttb_time ;

 gf180mcu_fd_sc_mcu7t5v0__or2_4 _0_ (.A1(prog_en32),
    .A2(read_en),
    .Z(dec_en));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_0_clk (.I(clk),
    .Z(clknet_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_0_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_0_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_10_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_10_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_11_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_11_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_12_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_12_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_13_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_13_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_14_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_14_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_15_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_15_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_1_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_1_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_2_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_2_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_3_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_3_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_4_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_4_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_5_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_5_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_6_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_6_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_7_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_7_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_8_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_8_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_4 clkbuf_4_9_0_clk (.I(clknet_0_clk),
    .Z(clknet_4_9_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_4 clkload0 (.I(clknet_4_0_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_3 clkload1 (.I(clknet_4_1_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_3 clkload10 (.I(clknet_4_11_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_4 clkload11 (.I(clknet_4_12_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_3 clkload12 (.I(clknet_4_13_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_4 clkload13 (.I(clknet_4_14_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_3 clkload14 (.I(clknet_4_15_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_3 clkload2 (.I(clknet_4_2_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_4 clkload3 (.I(clknet_4_3_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_4 clkload4 (.I(clknet_4_4_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_4 clkload5 (.I(clknet_4_5_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_3 clkload6 (.I(clknet_4_6_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_4 clkload7 (.I(clknet_4_7_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_4 clkload8 (.I(clknet_4_8_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__inv_3 clkload9 (.I(clknet_4_9_0_clk));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 place32 (.I(net12),
    .Z(prog_en32));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 place33 (.I(net13),
    .Z(pump_en33));
 gf180mcu_fd_sc_mcu7t5v0__inv_2 \u_col_dec/_2_  (.I(col_sel[0]),
    .ZN(\u_col_dec/_0_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_2 \u_col_dec/_3_  (.A1(dec_en),
    .A2(\u_col_dec/_0_ ),
    .A3(col_sel[1]),
    .Z(col_onehot[2]));
 gf180mcu_fd_sc_mcu7t5v0__inv_2 \u_col_dec/_4_  (.I(col_sel[1]),
    .ZN(\u_col_dec/_1_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_2 \u_col_dec/_5_  (.A1(dec_en),
    .A2(col_sel[0]),
    .A3(\u_col_dec/_1_ ),
    .Z(col_onehot[1]));
 gf180mcu_fd_sc_mcu7t5v0__and3_2 \u_col_dec/_6_  (.A1(dec_en),
    .A2(\u_col_dec/_0_ ),
    .A3(\u_col_dec/_1_ ),
    .Z(col_onehot[0]));
 gf180mcu_fd_sc_mcu7t5v0__inv_2 \u_regs/_0613_  (.I(\u_regs/cs_2 ),
    .ZN(miso_oe));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0614_  (.A1(\u_regs/rd_busy ),
    .A2(net12),
    .ZN(\u_regs/_0135_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0615_  (.I(\u_regs/_0135_ ),
    .ZN(busy));
 gf180mcu_fd_sc_mcu7t5v0__inv_1 \u_regs/_0616_  (.I(prog_en32),
    .ZN(\u_regs/_0136_ ));
 gf180mcu_fd_sc_mcu7t5v0__or4_1 \u_regs/_0617_  (.A1(\u_regs/pw_cnt [10]),
    .A2(\u_regs/pw_cnt [11]),
    .A3(\u_regs/pw_cnt [12]),
    .A4(\u_regs/pw_cnt [15]),
    .Z(\u_regs/_0137_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_0618_  (.A1(\u_regs/pw_cnt [6]),
    .A2(\u_regs/pw_cnt [7]),
    .A3(\u_regs/pw_cnt [8]),
    .Z(\u_regs/_0138_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0619_  (.I(\u_regs/pw_cnt [0]),
    .ZN(\u_regs/_0139_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0620_  (.A1(\u_regs/_0139_ ),
    .A2(\u_regs/pw_cnt [1]),
    .A3(\u_regs/pw_cnt [3]),
    .A4(\u_regs/pw_cnt [4]),
    .ZN(\u_regs/_0140_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0621_  (.A1(\u_regs/pw_cnt [2]),
    .A2(\u_regs/pw_cnt [5]),
    .ZN(\u_regs/_0141_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0622_  (.A1(\u_regs/pw_cnt [13]),
    .A2(\u_regs/pw_cnt [14]),
    .ZN(\u_regs/_0142_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0623_  (.A1(\u_regs/_0140_ ),
    .A2(\u_regs/_0141_ ),
    .A3(\u_regs/_0142_ ),
    .ZN(\u_regs/_0143_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0624_  (.A1(\u_regs/pw_cnt [9]),
    .A2(\u_regs/_0137_ ),
    .A3(\u_regs/_0138_ ),
    .A4(\u_regs/_0143_ ),
    .ZN(\u_regs/_0144_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0625_  (.A1(\u_regs/_0136_ ),
    .A2(\u_regs/_0144_ ),
    .ZN(\u_regs/_0145_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0626_  (.I(\u_regs/cs_d ),
    .ZN(\u_regs/_0146_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_4 \u_regs/_0627_  (.A1(\u_regs/net35 ),
    .A2(\u_regs/bitcnt [3]),
    .A3(\u_regs/bitcnt [0]),
    .A4(\u_regs/net36 ),
    .ZN(\u_regs/_0147_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_2 \u_regs/_0628_  (.A1(\u_regs/cs_2 ),
    .A2(\u_regs/_0146_ ),
    .A3(\u_regs/bitcnt [4]),
    .A4(\u_regs/_0147_ ),
    .ZN(\u_regs/_0148_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0630_  (.I(\u_regs/net42 ),
    .ZN(\u_regs/_0150_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_0631_  (.A1(\u_regs/cmd [1]),
    .A2(\u_regs/cmd [0]),
    .Z(\u_regs/_0151_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0632_  (.A1(\u_regs/_0150_ ),
    .A2(\u_regs/_0151_ ),
    .ZN(\u_regs/_0152_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_0633_  (.A1(\u_regs/cmd [5]),
    .A2(\u_regs/cmd [4]),
    .A3(\u_regs/cmd [6]),
    .Z(\u_regs/_0153_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi211_1 \u_regs/_0634_  (.A1(\u_regs/cmd [3]),
    .A2(\u_regs/_0152_ ),
    .B(\u_regs/_0153_ ),
    .C(\u_regs/cmd [7]),
    .ZN(\u_regs/_0154_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0635_  (.A1(\u_regs/_0148_ ),
    .A2(\u_regs/_0154_ ),
    .ZN(\u_regs/_0155_ ));
 gf180mcu_fd_sc_mcu7t5v0__or4_4 \u_regs/_0636_  (.A1(\u_regs/cmd [5]),
    .A2(\u_regs/cmd [4]),
    .A3(\u_regs/cmd [3]),
    .A4(\u_regs/cmd [6]),
    .Z(\u_regs/_0156_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_0637_  (.A1(\u_regs/cmd [1]),
    .A2(\u_regs/net42 ),
    .A3(\u_regs/_0156_ ),
    .Z(\u_regs/_0157_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0638_  (.A1(\u_regs/cmd [1]),
    .A2(\u_regs/net43 ),
    .ZN(\u_regs/_0158_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_0639_  (.A1(\u_regs/net42 ),
    .A2(\u_regs/_0156_ ),
    .A3(\u_regs/_0158_ ),
    .Z(\u_regs/_0159_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0641_  (.I(\u_regs/net43 ),
    .ZN(\u_regs/_0161_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0642_  (.A1(\u_regs/cmd [5]),
    .A2(\u_regs/cmd [4]),
    .A3(\u_regs/cmd [3]),
    .A4(\u_regs/cmd [6]),
    .ZN(\u_regs/_0162_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0643_  (.A1(\u_regs/cmd [1]),
    .A2(\u_regs/_0161_ ),
    .A3(\u_regs/net42 ),
    .A4(\u_regs/_0162_ ),
    .ZN(\u_regs/_0163_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0644_  (.A1(\u_regs/_0157_ ),
    .A2(\u_regs/_0159_ ),
    .A3(\u_regs/_0163_ ),
    .ZN(\u_regs/_0164_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0645_  (.I(\u_regs/cmd [3]),
    .ZN(\u_regs/_0165_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_2 \u_regs/_0646_  (.A1(\u_regs/_0165_ ),
    .A2(\u_regs/net42 ),
    .A3(\u_regs/_0153_ ),
    .A4(\u_regs/_0158_ ),
    .ZN(\u_regs/_0166_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0649_  (.A1(\u_regs/dat [1]),
    .A2(\u_regs/net41 ),
    .ZN(\u_regs/_0169_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0650_  (.I(net13),
    .ZN(\u_regs/_0170_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0651_  (.A1(\u_regs/_0157_ ),
    .A2(\u_regs/_0169_ ),
    .B(\u_regs/_0170_ ),
    .ZN(\u_regs/_0171_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0652_  (.A1(\u_regs/_0164_ ),
    .A2(\u_regs/_0166_ ),
    .B(\u_regs/_0171_ ),
    .ZN(\u_regs/_0172_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_1 \u_regs/_0653_  (.A1(\u_regs/_0157_ ),
    .A2(\u_regs/_0159_ ),
    .A3(\u_regs/_0163_ ),
    .Z(\u_regs/_0173_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0654_  (.I(\u_regs/dat [2]),
    .ZN(\u_regs/_0174_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0655_  (.A1(\u_regs/dat [5]),
    .A2(\u_regs/dat [3]),
    .ZN(\u_regs/_0175_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0656_  (.A1(\u_regs/dat [6]),
    .A2(\u_regs/dat [4]),
    .A3(\u_regs/dat [7]),
    .ZN(\u_regs/_0176_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0657_  (.A1(\u_regs/dat [1]),
    .A2(\u_regs/dat [0]),
    .ZN(\u_regs/_0177_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0658_  (.A1(\u_regs/_0174_ ),
    .A2(\u_regs/_0175_ ),
    .A3(\u_regs/_0176_ ),
    .A4(\u_regs/_0177_ ),
    .ZN(\u_regs/_0178_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0659_  (.A1(\u_regs/pw_r [3]),
    .A2(\u_regs/pw_r [2]),
    .A3(\u_regs/pw_r [1]),
    .A4(\u_regs/pw_r [0]),
    .ZN(\u_regs/_0179_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0660_  (.A1(\u_regs/pw_r [7]),
    .A2(\u_regs/pw_r [6]),
    .A3(\u_regs/pw_r [5]),
    .A4(\u_regs/pw_r [4]),
    .ZN(\u_regs/_0180_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0661_  (.A1(\u_regs/_0179_ ),
    .A2(\u_regs/_0180_ ),
    .ZN(\u_regs/_0181_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0662_  (.A1(\u_regs/_0178_ ),
    .A2(\u_regs/_0181_ ),
    .B(\u_regs/_0166_ ),
    .ZN(\u_regs/_0182_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0663_  (.I(\u_regs/cmd [1]),
    .ZN(\u_regs/_0183_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_4 \u_regs/_0664_  (.A1(\u_regs/_0183_ ),
    .A2(\u_regs/net43 ),
    .A3(\u_regs/net42 ),
    .A4(\u_regs/_0156_ ),
    .ZN(\u_regs/_0184_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0665_  (.A1(\u_regs/cmd [3]),
    .A2(\u_regs/cmd [6]),
    .ZN(\u_regs/_0185_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0666_  (.A1(\u_regs/cmd [5]),
    .A2(\u_regs/cmd [4]),
    .ZN(\u_regs/_0186_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_2 \u_regs/_0667_  (.A1(\u_regs/net42 ),
    .A2(\u_regs/_0151_ ),
    .A3(\u_regs/_0185_ ),
    .A4(\u_regs/_0186_ ),
    .ZN(\u_regs/_0187_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0668_  (.A1(\u_regs/_0184_ ),
    .A2(\u_regs/_0187_ ),
    .ZN(\u_regs/_0188_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0669_  (.A1(\u_regs/_0173_ ),
    .A2(\u_regs/_0182_ ),
    .A3(\u_regs/_0188_ ),
    .ZN(\u_regs/_0189_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0670_  (.A1(\u_regs/cmd [7]),
    .A2(\u_regs/_0135_ ),
    .ZN(\u_regs/_0190_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0671_  (.A1(\u_regs/pw_r [10]),
    .A2(\u_regs/pw_r [9]),
    .A3(\u_regs/pw_r [8]),
    .A4(\u_regs/pw_r [15]),
    .ZN(\u_regs/_0191_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0672_  (.A1(\u_regs/pw_r [14]),
    .A2(\u_regs/pw_r [13]),
    .A3(\u_regs/pw_r [12]),
    .A4(\u_regs/pw_r [11]),
    .ZN(\u_regs/_0192_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0673_  (.A1(\u_regs/_0191_ ),
    .A2(\u_regs/_0192_ ),
    .ZN(\u_regs/_0193_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0674_  (.A1(\u_regs/_0159_ ),
    .A2(\u_regs/_0178_ ),
    .A3(\u_regs/_0193_ ),
    .ZN(\u_regs/_0194_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0675_  (.A1(\u_regs/_0190_ ),
    .A2(\u_regs/_0194_ ),
    .ZN(\u_regs/_0195_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0676_  (.A1(\u_regs/cs_2 ),
    .A2(\u_regs/_0146_ ),
    .ZN(\u_regs/_0196_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0677_  (.A1(\u_regs/dat [1]),
    .A2(\u_regs/dat [2]),
    .ZN(\u_regs/_0197_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0678_  (.A1(\u_regs/dat [2]),
    .A2(\u_regs/_0177_ ),
    .B1(\u_regs/_0197_ ),
    .B2(\u_regs/net41 ),
    .ZN(\u_regs/_0198_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0679_  (.A1(\u_regs/dat [2]),
    .A2(\u_regs/net41 ),
    .B(\u_regs/dat [1]),
    .ZN(\u_regs/_0199_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_1 \u_regs/_0680_  (.A1(\u_regs/_0175_ ),
    .A2(\u_regs/_0176_ ),
    .A3(\u_regs/_0199_ ),
    .Z(\u_regs/_0200_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai221_1 \u_regs/_0681_  (.A1(\u_regs/_0147_ ),
    .A2(\u_regs/_0196_ ),
    .B1(\u_regs/_0198_ ),
    .B2(\u_regs/_0170_ ),
    .C(\u_regs/_0200_ ),
    .ZN(\u_regs/_0201_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_1 \u_regs/_0682_  (.A1(\u_regs/_0174_ ),
    .A2(\u_regs/_0175_ ),
    .A3(\u_regs/_0176_ ),
    .Z(\u_regs/_0202_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0683_  (.A1(\u_regs/_0157_ ),
    .A2(\u_regs/_0163_ ),
    .B(\u_regs/_0202_ ),
    .ZN(\u_regs/_0203_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi221_1 \u_regs/_0684_  (.A1(\u_regs/_0170_ ),
    .A2(\u_regs/_0187_ ),
    .B1(\u_regs/_0201_ ),
    .B2(\u_regs/_0184_ ),
    .C(\u_regs/_0203_ ),
    .ZN(\u_regs/_0204_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0685_  (.A1(\u_regs/_0172_ ),
    .A2(\u_regs/_0189_ ),
    .A3(\u_regs/_0195_ ),
    .A4(\u_regs/_0204_ ),
    .ZN(\u_regs/_0205_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0686_  (.A1(\u_regs/_0147_ ),
    .A2(\u_regs/_0196_ ),
    .ZN(\u_regs/_0206_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0687_  (.A1(\u_regs/_0155_ ),
    .A2(\u_regs/_0205_ ),
    .B(\u_regs/_0206_ ),
    .ZN(\u_regs/_0207_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0688_  (.I(\u_regs/arm_cnt [6]),
    .ZN(\u_regs/_0208_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0689_  (.A1(\u_regs/arm_cnt [4]),
    .A2(\u_regs/arm_cnt [5]),
    .ZN(\u_regs/_0209_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0690_  (.A1(\u_regs/arm_cnt [7]),
    .A2(\u_regs/arm_cnt [8]),
    .ZN(\u_regs/_0210_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0691_  (.A1(\u_regs/arm_cnt [0]),
    .A2(\u_regs/_0208_ ),
    .A3(\u_regs/_0209_ ),
    .A4(\u_regs/_0210_ ),
    .ZN(\u_regs/_0211_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0692_  (.A1(\u_regs/arm_cnt [1]),
    .A2(\u_regs/arm_cnt [2]),
    .A3(\u_regs/arm_cnt [3]),
    .ZN(\u_regs/_0212_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0693_  (.A1(\u_regs/arm_cnt [9]),
    .A2(\u_regs/arm_cnt [10]),
    .A3(\u_regs/arm_cnt [11]),
    .A4(\u_regs/arm_cnt [12]),
    .ZN(\u_regs/_0213_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0694_  (.A1(\u_regs/_0212_ ),
    .A2(\u_regs/_0213_ ),
    .ZN(\u_regs/_0214_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0695_  (.A1(prog_en32),
    .A2(\u_regs/_0170_ ),
    .ZN(\u_regs/_0215_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0696_  (.A1(\u_regs/_0211_ ),
    .A2(\u_regs/_0214_ ),
    .B(\u_regs/_0215_ ),
    .ZN(\u_regs/_0216_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0697_  (.I(\u_regs/_0216_ ),
    .ZN(\u_regs/_0217_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0698_  (.A1(pump_en33),
    .A2(\u_regs/_0145_ ),
    .B1(\u_regs/_0207_ ),
    .B2(\u_regs/_0217_ ),
    .ZN(\u_regs/_0218_ ));
 gf180mcu_fd_sc_mcu7t5v0__and4_1 \u_regs/_0699_  (.A1(\u_regs/cs_2 ),
    .A2(\u_regs/_0146_ ),
    .A3(\u_regs/net34 ),
    .A4(\u_regs/_0147_ ),
    .Z(\u_regs/_0219_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_4 \u_regs/_0700_  (.A1(\u_regs/cmd [7]),
    .A2(\u_regs/_0135_ ),
    .A3(\u_regs/_0219_ ),
    .A4(\u_regs/_0184_ ),
    .ZN(\u_regs/_0220_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0701_  (.I(\u_regs/ttb_lat ),
    .ZN(\u_regs/_0221_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0702_  (.A1(\u_regs/ttb_run ),
    .A2(\u_regs/_0221_ ),
    .A3(\u_regs/bd_2 ),
    .ZN(\u_regs/_0222_ ));
 gf180mcu_fd_sc_mcu7t5v0__or4_2 \u_regs/_0703_  (.A1(\u_regs/ttb_cnt [9]),
    .A2(\u_regs/ttb_cnt [8]),
    .A3(\u_regs/ttb_cnt [6]),
    .A4(\u_regs/ttb_cnt [7]),
    .Z(\u_regs/_0223_ ));
 gf180mcu_fd_sc_mcu7t5v0__or4_2 \u_regs/_0704_  (.A1(\u_regs/ttb_cnt [5]),
    .A2(\u_regs/ttb_cnt [4]),
    .A3(\u_regs/ttb_cnt [10]),
    .A4(\u_regs/ttb_cnt [11]),
    .Z(\u_regs/_0224_ ));
 gf180mcu_fd_sc_mcu7t5v0__or4_2 \u_regs/_0705_  (.A1(\u_regs/ttb_cnt [2]),
    .A2(\u_regs/ttb_cnt [3]),
    .A3(\u_regs/ttb_cnt [1]),
    .A4(\u_regs/ttb_cnt [12]),
    .Z(\u_regs/_0225_ ));
 gf180mcu_fd_sc_mcu7t5v0__or4_2 \u_regs/_0706_  (.A1(\u_regs/ttb_cnt [13]),
    .A2(\u_regs/ttb_cnt [14]),
    .A3(\u_regs/ttb_cnt [15]),
    .A4(\u_regs/ttb_cnt [16]),
    .Z(\u_regs/_0226_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_2 \u_regs/_0707_  (.A1(\u_regs/_0223_ ),
    .A2(\u_regs/_0224_ ),
    .A3(\u_regs/_0225_ ),
    .A4(\u_regs/_0226_ ),
    .ZN(\u_regs/_0227_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_2 \u_regs/_0708_  (.A1(\u_regs/_0222_ ),
    .A2(\u_regs/_0227_ ),
    .Z(\u_regs/_0228_ ));
 gf180mcu_fd_sc_mcu7t5v0__inv_1 \u_regs/_0709_  (.I(\u_regs/_0228_ ),
    .ZN(\u_regs/_0229_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0710_  (.A1(prog_en32),
    .A2(\u_regs/ttb_end_det ),
    .A3(\u_regs/_0229_ ),
    .ZN(\u_regs/_0230_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0711_  (.A1(\u_regs/_0178_ ),
    .A2(\u_regs/_0220_ ),
    .B(\u_regs/_0230_ ),
    .ZN(\u_regs/_0231_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_2 \u_regs/_0712_  (.A1(\u_regs/_0190_ ),
    .A2(\u_regs/_0148_ ),
    .ZN(\u_regs/_0232_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_2 \u_regs/_0713_  (.A1(pump_en33),
    .A2(\u_regs/_0187_ ),
    .A3(\u_regs/_0232_ ),
    .Z(\u_regs/_0233_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0714_  (.A1(\u_regs/_0175_ ),
    .A2(\u_regs/_0176_ ),
    .ZN(\u_regs/_0234_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0715_  (.A1(\u_regs/net41 ),
    .A2(\u_regs/_0197_ ),
    .ZN(\u_regs/_0235_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_2 \u_regs/_0716_  (.A1(pump_en33),
    .A2(\u_regs/_0234_ ),
    .A3(\u_regs/_0235_ ),
    .A4(\u_regs/_0220_ ),
    .ZN(\u_regs/_0236_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0717_  (.A1(\u_regs/net24 ),
    .A2(\u_regs/_0236_ ),
    .ZN(\u_regs/_0237_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0718_  (.A1(\u_regs/_0218_ ),
    .A2(\u_regs/_0231_ ),
    .B(\u_regs/_0237_ ),
    .ZN(\u_regs/_0000_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0720_  (.A1(\u_regs/_0145_ ),
    .A2(\u_regs/_0230_ ),
    .B(\u_regs/net25 ),
    .ZN(\u_regs/_0239_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0721_  (.I(\u_regs/_0239_ ),
    .ZN(\u_regs/_0002_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0722_  (.I(\u_regs/rd_cnt [7]),
    .ZN(\u_regs/_0240_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0723_  (.A1(\u_regs/rd_cnt [5]),
    .A2(\u_regs/rd_cnt [6]),
    .ZN(\u_regs/_0241_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0724_  (.A1(\u_regs/rd_cnt [1]),
    .A2(\u_regs/rd_cnt [3]),
    .A3(\u_regs/rd_cnt [2]),
    .A4(\u_regs/rd_cnt [4]),
    .ZN(\u_regs/_0242_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0725_  (.A1(\u_regs/rd_cnt [0]),
    .A2(\u_regs/_0240_ ),
    .A3(\u_regs/_0241_ ),
    .A4(\u_regs/_0242_ ),
    .ZN(\u_regs/_0243_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0726_  (.A1(\u_regs/dat [2]),
    .A2(\u_regs/_0177_ ),
    .ZN(\u_regs/_0244_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_2 \u_regs/_0727_  (.A1(pump_en33),
    .A2(\u_regs/_0234_ ),
    .A3(\u_regs/_0244_ ),
    .A4(\u_regs/_0220_ ),
    .ZN(\u_regs/_0245_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0728_  (.A1(\u_regs/net31 ),
    .A2(\u_regs/_0243_ ),
    .B(\u_regs/net23 ),
    .ZN(\u_regs/_0246_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0729_  (.I(\u_regs/_0246_ ),
    .ZN(\u_regs/_0001_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_0730_  (.A1(miso_oe),
    .A2(\u_regs/miso_r ),
    .Z(miso));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0731_  (.I(\u_regs/net31 ),
    .ZN(\u_regs/_0247_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0733_  (.A1(\u_regs/_0247_ ),
    .A2(prog_en32),
    .A3(pump_en33),
    .ZN(read_en));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0734_  (.A1(\u_regs/ttb_run ),
    .A2(\u_regs/_0221_ ),
    .ZN(\u_regs/_0249_ ));
 gf180mcu_fd_sc_mcu7t5v0__and4_2 \u_regs/_0736_  (.A1(\u_regs/ttb_cnt [2]),
    .A2(\u_regs/ttb_cnt [3]),
    .A3(\u_regs/net39 ),
    .A4(\u_regs/ttb_cnt [0]),
    .Z(\u_regs/_0251_ ));
 gf180mcu_fd_sc_mcu7t5v0__and4_1 \u_regs/_0737_  (.A1(\u_regs/ttb_cnt [5]),
    .A2(\u_regs/ttb_cnt [4]),
    .A3(\u_regs/ttb_cnt [6]),
    .A4(\u_regs/_0251_ ),
    .Z(\u_regs/_0252_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0738_  (.A1(\u_regs/ttb_cnt [7]),
    .A2(\u_regs/_0252_ ),
    .ZN(\u_regs/_0253_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_0739_  (.A1(\u_regs/ttb_cnt [7]),
    .A2(\u_regs/_0252_ ),
    .Z(\u_regs/_0254_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0740_  (.A1(pump_en33),
    .A2(\u_regs/_0187_ ),
    .A3(\u_regs/_0232_ ),
    .ZN(\u_regs/_0255_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0741_  (.A1(\u_regs/_0249_ ),
    .A2(\u_regs/_0255_ ),
    .ZN(\u_regs/_0256_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0742_  (.I(\u_regs/ttb_cnt [7]),
    .ZN(\u_regs/_0257_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai32_1 \u_regs/_0743_  (.A1(\u_regs/_0249_ ),
    .A2(\u_regs/_0253_ ),
    .A3(\u_regs/_0254_ ),
    .B1(\u_regs/_0256_ ),
    .B2(\u_regs/_0257_ ),
    .ZN(\u_regs/_0003_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_0744_  (.A1(\u_regs/ttb_cnt [4]),
    .A2(\u_regs/_0251_ ),
    .Z(\u_regs/_0258_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0745_  (.A1(\u_regs/ttb_cnt [5]),
    .A2(\u_regs/_0258_ ),
    .B(\u_regs/ttb_cnt [6]),
    .ZN(\u_regs/_0259_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0746_  (.I(\u_regs/ttb_cnt [6]),
    .ZN(\u_regs/_0260_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai32_1 \u_regs/_0747_  (.A1(\u_regs/_0249_ ),
    .A2(\u_regs/_0252_ ),
    .A3(\u_regs/_0259_ ),
    .B1(\u_regs/_0256_ ),
    .B2(\u_regs/_0260_ ),
    .ZN(\u_regs/_0004_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0748_  (.I(\u_regs/ttb_run ),
    .ZN(\u_regs/_0261_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0749_  (.A1(\u_regs/_0261_ ),
    .A2(\u_regs/ttb_lat ),
    .ZN(\u_regs/_0262_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0750_  (.A1(\u_regs/net28 ),
    .A2(\u_regs/net24 ),
    .ZN(\u_regs/_0263_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0751_  (.A1(\u_regs/ttb_cnt [5]),
    .A2(\u_regs/_0258_ ),
    .Z(\u_regs/_0264_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0752_  (.A1(\u_regs/ttb_cnt [5]),
    .A2(\u_regs/_0263_ ),
    .B1(\u_regs/_0264_ ),
    .B2(\u_regs/net28 ),
    .ZN(\u_regs/_0265_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0753_  (.I(\u_regs/_0265_ ),
    .ZN(\u_regs/_0005_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_4 \u_regs/_0754_  (.A1(\u_regs/_0220_ ),
    .A2(\u_regs/_0234_ ),
    .A3(\u_regs/_0235_ ),
    .A4(pump_en33),
    .ZN(\u_regs/_0266_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0755_  (.A1(prog_en32),
    .A2(\u_regs/_0261_ ),
    .ZN(\u_regs/_0267_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_0756_  (.A1(\u_regs/ttb_drain ),
    .A2(\u_regs/_0267_ ),
    .Z(\u_regs/_0268_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_2 \u_regs/_0757_  (.A1(\u_regs/_0229_ ),
    .A2(\u_regs/_0233_ ),
    .A3(\u_regs/_0268_ ),
    .Z(\u_regs/_0269_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_4 \u_regs/_0758_  (.A1(\u_regs/_0269_ ),
    .A2(\u_regs/_0266_ ),
    .ZN(\u_regs/_0270_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0759_  (.A1(\u_regs/ttb_en ),
    .A2(\u_regs/net24 ),
    .B1(\u_regs/net44 ),
    .B2(\u_regs/ttb_run ),
    .ZN(\u_regs/_0271_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0760_  (.I(\u_regs/_0271_ ),
    .ZN(\u_regs/_0006_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0761_  (.I(\u_regs/sck_d ),
    .ZN(\u_regs/_0272_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0762_  (.A1(miso_oe),
    .A2(\u_regs/_0272_ ),
    .A3(\u_regs/sck_2 ),
    .ZN(\u_regs/_0273_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_4 \u_regs/_0763_  (.A1(\u_regs/bitcnt [3]),
    .A2(\u_regs/cs_d ),
    .A3(\u_regs/net34 ),
    .A4(\u_regs/_0273_ ),
    .ZN(\u_regs/_0274_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0764_  (.I0(\u_regs/cmd [6]),
    .I1(\u_regs/cmd [5]),
    .S(\u_regs/net27 ),
    .Z(\u_regs/_0007_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0765_  (.I0(\u_regs/cmd [5]),
    .I1(\u_regs/cmd [4]),
    .S(\u_regs/net27 ),
    .Z(\u_regs/_0008_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0766_  (.I0(\u_regs/cmd [4]),
    .I1(\u_regs/cmd [3]),
    .S(\u_regs/net27 ),
    .Z(\u_regs/_0009_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0767_  (.A1(\u_regs/cmd [5]),
    .A2(\u_regs/cmd [4]),
    .A3(\u_regs/cmd [3]),
    .A4(\u_regs/cmd [2]),
    .ZN(\u_regs/_0275_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0768_  (.A1(\u_regs/_0183_ ),
    .A2(\u_regs/_0275_ ),
    .ZN(\u_regs/_0276_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0769_  (.A1(\u_regs/cmd [6]),
    .A2(\u_regs/_0276_ ),
    .ZN(\u_regs/_0277_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_0770_  (.A1(\u_regs/_0202_ ),
    .A2(\u_regs/_0232_ ),
    .Z(\u_regs/_0278_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0771_  (.A1(\u_regs/net43 ),
    .A2(\u_regs/_0277_ ),
    .A3(\u_regs/_0169_ ),
    .A4(\u_regs/_0278_ ),
    .ZN(\u_regs/_0279_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0772_  (.I0(\u_regs/dat [1]),
    .I1(col_sel[1]),
    .S(\u_regs/_0279_ ),
    .Z(\u_regs/_0010_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0773_  (.A1(\u_regs/_0178_ ),
    .A2(\u_regs/_0193_ ),
    .B(\u_regs/_0232_ ),
    .ZN(\u_regs/_0280_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_0774_  (.A1(\u_regs/_0159_ ),
    .A2(\u_regs/_0280_ ),
    .Z(\u_regs/_0281_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0776_  (.I0(\u_regs/dat [7]),
    .I1(\u_regs/pw_r [7]),
    .S(\u_regs/_0281_ ),
    .Z(\u_regs/_0011_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0777_  (.I0(\u_regs/cmd [3]),
    .I1(\u_regs/net42 ),
    .S(\u_regs/net27 ),
    .Z(\u_regs/_0012_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0778_  (.I0(\u_regs/net42 ),
    .I1(\u_regs/cmd [1]),
    .S(\u_regs/net27 ),
    .Z(\u_regs/_0013_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0779_  (.I0(\u_regs/cmd [1]),
    .I1(\u_regs/net43 ),
    .S(\u_regs/net27 ),
    .Z(\u_regs/_0014_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0780_  (.I0(\u_regs/net43 ),
    .I1(\u_regs/mosi_2 ),
    .S(\u_regs/net27 ),
    .Z(\u_regs/_0015_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0781_  (.A1(\u_regs/ttb_cnt [4]),
    .A2(\u_regs/_0251_ ),
    .Z(\u_regs/_0283_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0782_  (.A1(\u_regs/ttb_cnt [4]),
    .A2(\u_regs/_0263_ ),
    .B1(\u_regs/_0283_ ),
    .B2(\u_regs/net28 ),
    .ZN(\u_regs/_0284_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0783_  (.I(\u_regs/_0284_ ),
    .ZN(\u_regs/_0016_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0784_  (.A1(\u_regs/_0161_ ),
    .A2(\u_regs/_0277_ ),
    .A3(\u_regs/_0169_ ),
    .A4(\u_regs/_0278_ ),
    .ZN(\u_regs/_0285_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0785_  (.I0(\u_regs/net41 ),
    .I1(row_sel[0]),
    .S(\u_regs/_0285_ ),
    .Z(\u_regs/_0017_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0787_  (.I(\u_regs/arm_cnt [9]),
    .ZN(\u_regs/_0287_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_0788_  (.A1(\u_regs/arm_cnt [4]),
    .A2(\u_regs/arm_cnt [5]),
    .Z(\u_regs/_0288_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0789_  (.A1(\u_regs/arm_cnt [0]),
    .A2(\u_regs/arm_cnt [1]),
    .A3(\u_regs/arm_cnt [2]),
    .ZN(\u_regs/_0289_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai211_1 \u_regs/_0790_  (.A1(\u_regs/_0211_ ),
    .A2(\u_regs/_0214_ ),
    .B(\u_regs/_0289_ ),
    .C(\u_regs/_0215_ ),
    .ZN(\u_regs/_0290_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0791_  (.A1(\u_regs/arm_cnt [3]),
    .A2(\u_regs/arm_cnt [6]),
    .A3(\u_regs/_0288_ ),
    .A4(\u_regs/_0290_ ),
    .ZN(\u_regs/_0291_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0792_  (.A1(\u_regs/_0287_ ),
    .A2(\u_regs/_0210_ ),
    .A3(\u_regs/_0291_ ),
    .ZN(\u_regs/_0292_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0793_  (.A1(\u_regs/arm_cnt [10]),
    .A2(\u_regs/_0292_ ),
    .ZN(\u_regs/_0293_ ));
 gf180mcu_fd_sc_mcu7t5v0__xnor2_1 \u_regs/_0794_  (.A1(\u_regs/arm_cnt [11]),
    .A2(\u_regs/_0293_ ),
    .ZN(\u_regs/_0294_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0795_  (.A1(\u_regs/net22 ),
    .A2(\u_regs/_0294_ ),
    .ZN(\u_regs/_0018_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0796_  (.A1(\u_regs/arm_cnt [10]),
    .A2(\u_regs/_0292_ ),
    .Z(\u_regs/_0295_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0797_  (.A1(\u_regs/net22 ),
    .A2(\u_regs/_0295_ ),
    .ZN(\u_regs/_0019_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0799_  (.A1(\u_regs/_0228_ ),
    .A2(\u_regs/_0267_ ),
    .B(\u_regs/ttb_drain ),
    .ZN(\u_regs/_0297_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0800_  (.A1(\u_regs/net24 ),
    .A2(\u_regs/_0297_ ),
    .ZN(\u_regs/_0020_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0801_  (.I(\u_regs/arm_cnt [7]),
    .ZN(\u_regs/_0298_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0802_  (.A1(\u_regs/_0298_ ),
    .A2(\u_regs/_0291_ ),
    .ZN(\u_regs/_0299_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0803_  (.A1(\u_regs/arm_cnt [8]),
    .A2(\u_regs/_0299_ ),
    .B(\u_regs/arm_cnt [9]),
    .ZN(\u_regs/_0300_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0804_  (.A1(\u_regs/_0292_ ),
    .A2(\u_regs/_0300_ ),
    .B(\u_regs/net22 ),
    .ZN(\u_regs/_0021_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0805_  (.A1(\u_regs/arm_cnt [8]),
    .A2(\u_regs/_0299_ ),
    .Z(\u_regs/_0301_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0806_  (.A1(\u_regs/net22 ),
    .A2(\u_regs/_0301_ ),
    .ZN(\u_regs/_0022_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_0807_  (.A1(\u_regs/_0298_ ),
    .A2(\u_regs/_0291_ ),
    .Z(\u_regs/_0302_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0808_  (.A1(\u_regs/_0299_ ),
    .A2(\u_regs/_0302_ ),
    .B(\u_regs/net22 ),
    .ZN(\u_regs/_0023_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_0809_  (.A1(\u_regs/arm_cnt [3]),
    .A2(\u_regs/_0290_ ),
    .Z(\u_regs/_0303_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0810_  (.A1(\u_regs/_0288_ ),
    .A2(\u_regs/_0303_ ),
    .ZN(\u_regs/_0304_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0811_  (.A1(\u_regs/_0208_ ),
    .A2(\u_regs/_0304_ ),
    .Z(\u_regs/_0305_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0812_  (.A1(\u_regs/net22 ),
    .A2(\u_regs/_0305_ ),
    .ZN(\u_regs/_0024_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0813_  (.A1(\u_regs/arm_cnt [4]),
    .A2(\u_regs/_0303_ ),
    .ZN(\u_regs/_0306_ ));
 gf180mcu_fd_sc_mcu7t5v0__xnor2_1 \u_regs/_0814_  (.A1(\u_regs/arm_cnt [5]),
    .A2(\u_regs/_0306_ ),
    .ZN(\u_regs/_0307_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0815_  (.A1(\u_regs/net22 ),
    .A2(\u_regs/_0307_ ),
    .ZN(\u_regs/_0025_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0816_  (.A1(\u_regs/ttb_lat ),
    .A2(\u_regs/_0268_ ),
    .ZN(\u_regs/_0308_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0817_  (.A1(\u_regs/_0228_ ),
    .A2(\u_regs/_0308_ ),
    .B(\u_regs/net24 ),
    .ZN(\u_regs/_0026_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0818_  (.A1(\u_regs/arm_cnt [4]),
    .A2(\u_regs/_0303_ ),
    .Z(\u_regs/_0309_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0819_  (.A1(\u_regs/net22 ),
    .A2(\u_regs/_0309_ ),
    .ZN(\u_regs/_0027_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0820_  (.A1(\u_regs/arm_cnt [3]),
    .A2(\u_regs/_0290_ ),
    .ZN(\u_regs/_0310_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0821_  (.A1(\u_regs/_0303_ ),
    .A2(\u_regs/_0310_ ),
    .B(\u_regs/net22 ),
    .ZN(\u_regs/_0028_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_0822_  (.A1(\u_regs/arm_cnt [0]),
    .A2(\u_regs/_0216_ ),
    .Z(\u_regs/_0311_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0823_  (.A1(\u_regs/arm_cnt [1]),
    .A2(\u_regs/_0311_ ),
    .B(\u_regs/arm_cnt [2]),
    .ZN(\u_regs/_0312_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0824_  (.A1(\u_regs/_0290_ ),
    .A2(\u_regs/_0312_ ),
    .B(\u_regs/net22 ),
    .ZN(\u_regs/_0029_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0825_  (.A1(\u_regs/arm_cnt [1]),
    .A2(\u_regs/_0311_ ),
    .Z(\u_regs/_0313_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0826_  (.A1(\u_regs/net22 ),
    .A2(\u_regs/_0313_ ),
    .ZN(\u_regs/_0030_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0827_  (.A1(\u_regs/arm_cnt [0]),
    .A2(\u_regs/_0216_ ),
    .ZN(\u_regs/_0314_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0828_  (.A1(\u_regs/_0311_ ),
    .A2(\u_regs/_0314_ ),
    .B(\u_regs/net22 ),
    .ZN(\u_regs/_0031_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0829_  (.I(\u_regs/perr ),
    .ZN(\u_regs/_0315_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0830_  (.A1(\u_regs/net42 ),
    .A2(\u_regs/_0162_ ),
    .ZN(\u_regs/_0316_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0831_  (.A1(\u_regs/cmd [7]),
    .A2(\u_regs/_0148_ ),
    .A3(\u_regs/_0151_ ),
    .A4(\u_regs/_0316_ ),
    .ZN(\u_regs/_0317_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0832_  (.A1(\u_regs/_0315_ ),
    .A2(\u_regs/_0317_ ),
    .B(\u_regs/_0207_ ),
    .ZN(\u_regs/_0032_ ));
 gf180mcu_fd_sc_mcu7t5v0__inv_2 \u_regs/_0833_  (.I(\u_regs/_0266_ ),
    .ZN(\u_regs/_0318_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai31_1 \u_regs/_0834_  (.A1(\u_regs/arm_cnt [10]),
    .A2(\u_regs/arm_cnt [11]),
    .A3(\u_regs/_0292_ ),
    .B(\u_regs/arm_cnt [12]),
    .ZN(\u_regs/_0319_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0835_  (.I(\u_regs/arm_cnt [8]),
    .ZN(\u_regs/_0320_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0836_  (.A1(\u_regs/arm_cnt [6]),
    .A2(\u_regs/arm_cnt [7]),
    .ZN(\u_regs/_0321_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0837_  (.A1(\u_regs/_0320_ ),
    .A2(\u_regs/_0321_ ),
    .A3(\u_regs/_0213_ ),
    .A4(\u_regs/_0304_ ),
    .ZN(\u_regs/_0322_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0838_  (.A1(\u_regs/_0318_ ),
    .A2(\u_regs/_0319_ ),
    .A3(\u_regs/_0322_ ),
    .ZN(\u_regs/_0033_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_0839_  (.A1(\u_regs/_0148_ ),
    .A2(\u_regs/_0182_ ),
    .A3(\u_regs/_0190_ ),
    .Z(\u_regs/_0323_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0841_  (.I0(\u_regs/dat [7]),
    .I1(\u_regs/pw_r [15]),
    .S(\u_regs/_0323_ ),
    .Z(\u_regs/_0034_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_1 \u_regs/_0843_  (.A1(\u_regs/ttb_cnt [2]),
    .A2(\u_regs/net39 ),
    .A3(\u_regs/net40 ),
    .Z(\u_regs/_0326_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0844_  (.A1(\u_regs/ttb_cnt [3]),
    .A2(\u_regs/_0326_ ),
    .ZN(\u_regs/_0327_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0845_  (.I(\u_regs/ttb_cnt [3]),
    .ZN(\u_regs/_0328_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai32_1 \u_regs/_0846_  (.A1(\u_regs/_0249_ ),
    .A2(\u_regs/_0251_ ),
    .A3(\u_regs/_0327_ ),
    .B1(\u_regs/_0256_ ),
    .B2(\u_regs/_0328_ ),
    .ZN(\u_regs/_0035_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0847_  (.A1(\u_regs/net39 ),
    .A2(\u_regs/net40 ),
    .B(\u_regs/ttb_cnt [2]),
    .ZN(\u_regs/_0329_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0848_  (.I(\u_regs/ttb_cnt [2]),
    .ZN(\u_regs/_0330_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai32_1 \u_regs/_0849_  (.A1(\u_regs/_0249_ ),
    .A2(\u_regs/_0326_ ),
    .A3(\u_regs/_0329_ ),
    .B1(\u_regs/_0256_ ),
    .B2(\u_regs/_0330_ ),
    .ZN(\u_regs/_0036_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0850_  (.I0(\u_regs/dat [1]),
    .I1(row_sel[1]),
    .S(\u_regs/_0285_ ),
    .Z(\u_regs/_0037_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0851_  (.A1(\u_regs/net39 ),
    .A2(\u_regs/net40 ),
    .Z(\u_regs/_0331_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0852_  (.A1(\u_regs/net39 ),
    .A2(\u_regs/_0263_ ),
    .B1(\u_regs/_0331_ ),
    .B2(\u_regs/net28 ),
    .ZN(\u_regs/_0332_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0853_  (.I(\u_regs/_0332_ ),
    .ZN(\u_regs/_0038_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0854_  (.I0(\u_regs/net28 ),
    .I1(\u_regs/_0263_ ),
    .S(\u_regs/net40 ),
    .Z(\u_regs/_0039_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0855_  (.I0(\u_regs/cmd [7]),
    .I1(\u_regs/cmd [6]),
    .S(\u_regs/net27 ),
    .Z(\u_regs/_0040_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0856_  (.A1(\u_regs/net43 ),
    .A2(\u_regs/mosi_2 ),
    .ZN(\u_regs/_0333_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0857_  (.A1(\u_regs/_0276_ ),
    .A2(\u_regs/_0333_ ),
    .ZN(\u_regs/_0334_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0858_  (.I(\u_regs/mosi_2 ),
    .ZN(\u_regs/_0335_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0859_  (.A1(\u_regs/cmd [5]),
    .A2(\u_regs/cmd [4]),
    .A3(\u_regs/cmd [3]),
    .ZN(\u_regs/_0336_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0860_  (.A1(\u_regs/_0183_ ),
    .A2(\u_regs/net42 ),
    .A3(\u_regs/_0336_ ),
    .ZN(\u_regs/_0337_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0861_  (.A1(\u_regs/net43 ),
    .A2(\u_regs/_0335_ ),
    .A3(\u_regs/_0337_ ),
    .ZN(\u_regs/_0338_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0862_  (.A1(\u_regs/net43 ),
    .A2(\u_regs/_0335_ ),
    .ZN(\u_regs/_0339_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0863_  (.A1(\u_regs/_0337_ ),
    .A2(\u_regs/_0339_ ),
    .ZN(\u_regs/_0340_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0864_  (.A1(\u_regs/_0333_ ),
    .A2(\u_regs/_0337_ ),
    .ZN(\u_regs/_0341_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi222_1 \u_regs/_0865_  (.A1(\u_regs/ttb_time [6]),
    .A2(\u_regs/net26 ),
    .B1(\u_regs/_0340_ ),
    .B2(\u_regs/ttb_time [14]),
    .C1(\u_regs/_0341_ ),
    .C2(\u_regs/pw_r [14]),
    .ZN(\u_regs/_0342_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0866_  (.I(\u_regs/_0342_ ),
    .ZN(\u_regs/_0343_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0867_  (.A1(\u_regs/pw_r [6]),
    .A2(\u_regs/net21 ),
    .B(\u_regs/_0343_ ),
    .ZN(\u_regs/_0344_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0868_  (.A1(\u_regs/net35 ),
    .A2(\u_regs/net37 ),
    .A3(\u_regs/net36 ),
    .A4(\u_regs/net27 ),
    .ZN(\u_regs/_0345_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_0869_  (.A1(\u_regs/cmd [6]),
    .A2(\u_regs/_0345_ ),
    .Z(\u_regs/_0346_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0870_  (.A1(\u_regs/net35 ),
    .A2(\u_regs/net37 ),
    .A3(\u_regs/net36 ),
    .A4(\u_regs/net27 ),
    .ZN(\u_regs/_0347_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0871_  (.A1(\u_regs/rd_byte [6]),
    .A2(\u_regs/_0347_ ),
    .ZN(\u_regs/_0348_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0872_  (.A1(\u_regs/_0344_ ),
    .A2(\u_regs/_0346_ ),
    .B(\u_regs/_0348_ ),
    .ZN(\u_regs/_0041_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi222_1 \u_regs/_0873_  (.A1(\u_regs/ttb_time [5]),
    .A2(\u_regs/net26 ),
    .B1(\u_regs/_0340_ ),
    .B2(\u_regs/ttb_time [13]),
    .C1(\u_regs/_0341_ ),
    .C2(\u_regs/pw_r [13]),
    .ZN(\u_regs/_0349_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0874_  (.I(\u_regs/_0349_ ),
    .ZN(\u_regs/_0350_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0875_  (.A1(\u_regs/pw_r [5]),
    .A2(\u_regs/net21 ),
    .B(\u_regs/_0350_ ),
    .ZN(\u_regs/_0351_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0876_  (.A1(\u_regs/rd_byte [5]),
    .A2(\u_regs/_0347_ ),
    .ZN(\u_regs/_0352_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0877_  (.A1(\u_regs/_0346_ ),
    .A2(\u_regs/_0351_ ),
    .B(\u_regs/_0352_ ),
    .ZN(\u_regs/_0042_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0878_  (.I0(\u_regs/net41 ),
    .I1(col_sel[0]),
    .S(\u_regs/_0279_ ),
    .Z(\u_regs/_0043_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi222_1 \u_regs/_0879_  (.A1(\u_regs/ttb_time [4]),
    .A2(\u_regs/net26 ),
    .B1(\u_regs/_0340_ ),
    .B2(\u_regs/ttb_time [12]),
    .C1(\u_regs/_0341_ ),
    .C2(\u_regs/pw_r [12]),
    .ZN(\u_regs/_0353_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0880_  (.I(\u_regs/_0353_ ),
    .ZN(\u_regs/_0354_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0881_  (.A1(\u_regs/pw_r [4]),
    .A2(\u_regs/net21 ),
    .B(\u_regs/_0354_ ),
    .ZN(\u_regs/_0355_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0882_  (.A1(\u_regs/rd_byte [4]),
    .A2(\u_regs/_0347_ ),
    .ZN(\u_regs/_0356_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0883_  (.A1(\u_regs/_0346_ ),
    .A2(\u_regs/_0355_ ),
    .B(\u_regs/_0356_ ),
    .ZN(\u_regs/_0044_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_2 \u_regs/_0884_  (.A1(\u_regs/_0318_ ),
    .A2(\u_regs/_0255_ ),
    .ZN(\u_regs/_0357_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0885_  (.A1(\u_regs/ttb_det ),
    .A2(\u_regs/_0229_ ),
    .ZN(\u_regs/_0358_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0886_  (.A1(\u_regs/_0357_ ),
    .A2(\u_regs/_0358_ ),
    .ZN(\u_regs/_0045_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0887_  (.A1(\u_regs/cmd [1]),
    .A2(\u_regs/_0275_ ),
    .ZN(\u_regs/_0359_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0888_  (.A1(\u_regs/net43 ),
    .A2(\u_regs/mosi_2 ),
    .A3(\u_regs/_0359_ ),
    .ZN(\u_regs/_0360_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0889_  (.A1(\u_regs/pw_r [3]),
    .A2(\u_regs/net21 ),
    .B1(\u_regs/_0360_ ),
    .B2(\u_regs/perr ),
    .ZN(\u_regs/_0361_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi222_1 \u_regs/_0890_  (.A1(\u_regs/ttb_time [3]),
    .A2(\u_regs/net26 ),
    .B1(\u_regs/_0340_ ),
    .B2(\u_regs/ttb_time [11]),
    .C1(\u_regs/pw_r [11]),
    .C2(\u_regs/_0341_ ),
    .ZN(\u_regs/_0362_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0891_  (.A1(\u_regs/_0361_ ),
    .A2(\u_regs/_0362_ ),
    .B(\u_regs/_0346_ ),
    .ZN(\u_regs/_0363_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0892_  (.A1(\u_regs/rd_byte [3]),
    .A2(\u_regs/_0345_ ),
    .B(\u_regs/_0363_ ),
    .ZN(\u_regs/_0364_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0893_  (.I(\u_regs/_0364_ ),
    .ZN(\u_regs/_0046_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0894_  (.A1(\u_regs/pw_r [2]),
    .A2(\u_regs/net21 ),
    .B1(\u_regs/net26 ),
    .B2(\u_regs/ttb_time [2]),
    .ZN(\u_regs/_0365_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0895_  (.A1(\u_regs/_0276_ ),
    .A2(\u_regs/_0339_ ),
    .ZN(\u_regs/_0366_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0896_  (.A1(\u_regs/ttb_time [10]),
    .A2(\u_regs/_0340_ ),
    .B1(\u_regs/_0366_ ),
    .B2(\u_regs/net31 ),
    .ZN(\u_regs/_0367_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0897_  (.A1(\u_regs/_0333_ ),
    .A2(\u_regs/_0359_ ),
    .ZN(\u_regs/_0368_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi222_1 \u_regs/_0898_  (.A1(\u_regs/pw_r [10]),
    .A2(\u_regs/_0341_ ),
    .B1(\u_regs/_0360_ ),
    .B2(\u_regs/read_valid ),
    .C1(\u_regs/_0368_ ),
    .C2(\u_regs/ttb_first ),
    .ZN(\u_regs/_0369_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_1 \u_regs/_0899_  (.A1(\u_regs/_0365_ ),
    .A2(\u_regs/_0367_ ),
    .A3(\u_regs/_0369_ ),
    .Z(\u_regs/_0370_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0900_  (.A1(\u_regs/rd_byte [2]),
    .A2(\u_regs/_0347_ ),
    .ZN(\u_regs/_0371_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0901_  (.A1(\u_regs/_0346_ ),
    .A2(\u_regs/_0370_ ),
    .B(\u_regs/_0371_ ),
    .ZN(\u_regs/_0047_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0902_  (.A1(\u_regs/ttb_time [9]),
    .A2(\u_regs/_0340_ ),
    .ZN(\u_regs/_0372_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0903_  (.A1(\u_regs/ttb_time [1]),
    .A2(\u_regs/net26 ),
    .B1(\u_regs/_0341_ ),
    .B2(\u_regs/pw_r [9]),
    .ZN(\u_regs/_0373_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0904_  (.I(\u_regs/_0276_ ),
    .ZN(\u_regs/_0374_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0905_  (.A1(\u_regs/net43 ),
    .A2(\u_regs/_0335_ ),
    .ZN(\u_regs/_0375_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0906_  (.A1(col_sel[1]),
    .A2(\u_regs/_0374_ ),
    .A3(\u_regs/_0375_ ),
    .ZN(\u_regs/_0376_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0907_  (.A1(\u_regs/net43 ),
    .A2(\u_regs/mosi_2 ),
    .A3(\u_regs/_0276_ ),
    .ZN(\u_regs/_0377_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0908_  (.A1(row_sel[1]),
    .A2(\u_regs/_0377_ ),
    .ZN(\u_regs/_0378_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0909_  (.A1(\u_regs/_0339_ ),
    .A2(\u_regs/_0359_ ),
    .ZN(\u_regs/_0379_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi222_1 \u_regs/_0910_  (.A1(prog_en32),
    .A2(\u_regs/_0366_ ),
    .B1(\u_regs/_0379_ ),
    .B2(\u_regs/ttb_end_det ),
    .C1(\u_regs/ttb_cens ),
    .C2(\u_regs/_0368_ ),
    .ZN(\u_regs/_0380_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0911_  (.A1(\u_regs/_0378_ ),
    .A2(\u_regs/_0380_ ),
    .ZN(\u_regs/_0381_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi221_1 \u_regs/_0912_  (.A1(\u_regs/pw_r [1]),
    .A2(\u_regs/net21 ),
    .B1(\u_regs/_0360_ ),
    .B2(\u_regs/prog_done ),
    .C(\u_regs/_0381_ ),
    .ZN(\u_regs/_0382_ ));
 gf180mcu_fd_sc_mcu7t5v0__and4_1 \u_regs/_0913_  (.A1(\u_regs/_0372_ ),
    .A2(\u_regs/_0373_ ),
    .A3(\u_regs/_0376_ ),
    .A4(\u_regs/_0382_ ),
    .Z(\u_regs/_0383_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0914_  (.A1(\u_regs/rd_byte [1]),
    .A2(\u_regs/_0347_ ),
    .ZN(\u_regs/_0384_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0915_  (.A1(\u_regs/_0346_ ),
    .A2(\u_regs/_0383_ ),
    .B(\u_regs/_0384_ ),
    .ZN(\u_regs/_0048_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0916_  (.A1(\u_regs/pw_r [0]),
    .A2(\u_regs/net21 ),
    .ZN(\u_regs/_0385_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_1 \u_regs/_0917_  (.A1(col_sel[0]),
    .A2(\u_regs/_0374_ ),
    .A3(\u_regs/_0375_ ),
    .Z(\u_regs/_0386_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi221_1 \u_regs/_0918_  (.A1(\u_regs/ttb_det ),
    .A2(\u_regs/_0368_ ),
    .B1(\u_regs/_0366_ ),
    .B2(pump_en33),
    .C(\u_regs/_0386_ ),
    .ZN(\u_regs/_0387_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi222_1 \u_regs/_0919_  (.A1(\u_regs/ttb_time [0]),
    .A2(\u_regs/net26 ),
    .B1(\u_regs/_0340_ ),
    .B2(\u_regs/ttb_time [8]),
    .C1(\u_regs/pw_r [8]),
    .C2(\u_regs/_0341_ ),
    .ZN(\u_regs/_0388_ ));
 gf180mcu_fd_sc_mcu7t5v0__and4_1 \u_regs/_0920_  (.A1(\u_regs/cmd [1]),
    .A2(\u_regs/rdata ),
    .A3(\u_regs/_0275_ ),
    .A4(\u_regs/_0375_ ),
    .Z(\u_regs/_0389_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi221_1 \u_regs/_0921_  (.A1(busy),
    .A2(\u_regs/_0360_ ),
    .B1(\u_regs/_0379_ ),
    .B2(\u_regs/ttb_en ),
    .C(\u_regs/_0389_ ),
    .ZN(\u_regs/_0390_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0922_  (.A1(\u_regs/_0385_ ),
    .A2(\u_regs/_0387_ ),
    .A3(\u_regs/_0388_ ),
    .A4(\u_regs/_0390_ ),
    .ZN(\u_regs/_0391_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0923_  (.A1(row_sel[0]),
    .A2(\u_regs/_0377_ ),
    .B(\u_regs/_0391_ ),
    .ZN(\u_regs/_0392_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0924_  (.A1(\u_regs/rd_byte [0]),
    .A2(\u_regs/_0347_ ),
    .ZN(\u_regs/_0393_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0925_  (.A1(\u_regs/_0346_ ),
    .A2(\u_regs/_0392_ ),
    .B(\u_regs/_0393_ ),
    .ZN(\u_regs/_0049_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0926_  (.I(\u_regs/net37 ),
    .ZN(\u_regs/_0394_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_0927_  (.A1(\u_regs/net35 ),
    .A2(\u_regs/bitcnt [3]),
    .A3(\u_regs/_0394_ ),
    .A4(\u_regs/net36 ),
    .ZN(\u_regs/_0395_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi211_1 \u_regs/_0928_  (.A1(\u_regs/net34 ),
    .A2(\u_regs/_0395_ ),
    .B(\u_regs/_0273_ ),
    .C(\u_regs/_0394_ ),
    .ZN(\u_regs/_0396_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0929_  (.A1(miso_oe),
    .A2(\u_regs/cs_d ),
    .ZN(\u_regs/_0397_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0930_  (.A1(\u_regs/_0196_ ),
    .A2(\u_regs/_0397_ ),
    .ZN(\u_regs/_0398_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi211_1 \u_regs/_0931_  (.A1(\u_regs/_0394_ ),
    .A2(\u_regs/_0273_ ),
    .B(\u_regs/_0396_ ),
    .C(\u_regs/_0398_ ),
    .ZN(\u_regs/_0050_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_0932_  (.A1(\u_regs/net36 ),
    .A2(\u_regs/_0396_ ),
    .Z(\u_regs/_0399_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0933_  (.A1(\u_regs/net35 ),
    .A2(\u_regs/bitcnt [3]),
    .A3(\u_regs/_0399_ ),
    .ZN(\u_regs/_0400_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0934_  (.A1(\u_regs/net35 ),
    .A2(\u_regs/_0399_ ),
    .B(\u_regs/bitcnt [3]),
    .ZN(\u_regs/_0401_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0935_  (.A1(\u_regs/_0398_ ),
    .A2(\u_regs/_0401_ ),
    .ZN(\u_regs/_0402_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_0936_  (.A1(\u_regs/_0400_ ),
    .A2(\u_regs/_0402_ ),
    .Z(\u_regs/_0051_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0937_  (.I0(\u_regs/dat [6]),
    .I1(\u_regs/pw_r [6]),
    .S(\u_regs/_0281_ ),
    .Z(\u_regs/_0052_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0938_  (.I0(\u_regs/dat [5]),
    .I1(\u_regs/pw_r [5]),
    .S(\u_regs/_0281_ ),
    .Z(\u_regs/_0053_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0939_  (.A1(\u_regs/_0202_ ),
    .A2(\u_regs/_0232_ ),
    .ZN(\u_regs/_0403_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0940_  (.A1(\u_regs/_0163_ ),
    .A2(\u_regs/_0403_ ),
    .ZN(\u_regs/_0404_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0941_  (.I0(\u_regs/ttb_en ),
    .I1(\u_regs/net41 ),
    .S(\u_regs/_0404_ ),
    .Z(\u_regs/_0054_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0942_  (.I0(\u_regs/dat [4]),
    .I1(\u_regs/pw_r [4]),
    .S(\u_regs/_0281_ ),
    .Z(\u_regs/_0055_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0943_  (.I0(\u_regs/dat [3]),
    .I1(\u_regs/pw_r [3]),
    .S(\u_regs/_0281_ ),
    .Z(\u_regs/_0056_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0944_  (.I0(\u_regs/dat [2]),
    .I1(\u_regs/pw_r [2]),
    .S(\u_regs/_0281_ ),
    .Z(\u_regs/_0057_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_0945_  (.A1(\u_regs/ttb_time [15]),
    .A2(\u_regs/_0340_ ),
    .B1(\u_regs/_0341_ ),
    .B2(\u_regs/pw_r [15]),
    .ZN(\u_regs/_0405_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0946_  (.I(\u_regs/_0405_ ),
    .ZN(\u_regs/_0406_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi221_1 \u_regs/_0947_  (.A1(\u_regs/pw_r [7]),
    .A2(\u_regs/net21 ),
    .B1(\u_regs/net26 ),
    .B2(\u_regs/ttb_time [7]),
    .C(\u_regs/_0406_ ),
    .ZN(\u_regs/_0407_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0948_  (.A1(\u_regs/rd_byte [7]),
    .A2(\u_regs/_0347_ ),
    .ZN(\u_regs/_0408_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0949_  (.A1(\u_regs/_0346_ ),
    .A2(\u_regs/_0407_ ),
    .B(\u_regs/_0408_ ),
    .ZN(\u_regs/_0058_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0950_  (.I0(\u_regs/dat [1]),
    .I1(\u_regs/pw_r [1]),
    .S(\u_regs/_0281_ ),
    .Z(\u_regs/_0059_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0951_  (.I0(\u_regs/net41 ),
    .I1(\u_regs/pw_r [0]),
    .S(\u_regs/_0281_ ),
    .Z(\u_regs/_0060_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0952_  (.I0(\u_regs/dat [6]),
    .I1(\u_regs/pw_r [14]),
    .S(\u_regs/_0323_ ),
    .Z(\u_regs/_0061_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0953_  (.I0(\u_regs/dat [5]),
    .I1(\u_regs/pw_r [13]),
    .S(\u_regs/_0323_ ),
    .Z(\u_regs/_0062_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0954_  (.I0(\u_regs/dat [4]),
    .I1(\u_regs/pw_r [12]),
    .S(\u_regs/_0323_ ),
    .Z(\u_regs/_0063_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0955_  (.I0(\u_regs/dat [3]),
    .I1(\u_regs/pw_r [11]),
    .S(\u_regs/_0323_ ),
    .Z(\u_regs/_0064_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0956_  (.I0(\u_regs/dat [2]),
    .I1(\u_regs/pw_r [10]),
    .S(\u_regs/_0323_ ),
    .Z(\u_regs/_0065_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0957_  (.I0(\u_regs/dat [1]),
    .I1(\u_regs/pw_r [9]),
    .S(\u_regs/_0323_ ),
    .Z(\u_regs/_0066_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0958_  (.I0(\u_regs/net41 ),
    .I1(\u_regs/pw_r [8]),
    .S(\u_regs/_0323_ ),
    .Z(\u_regs/_0067_ ));
 gf180mcu_fd_sc_mcu7t5v0__xnor2_1 \u_regs/_0959_  (.A1(\u_regs/net35 ),
    .A2(\u_regs/_0399_ ),
    .ZN(\u_regs/_0409_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0960_  (.A1(\u_regs/_0398_ ),
    .A2(\u_regs/_0409_ ),
    .ZN(\u_regs/_0068_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0961_  (.I(\u_regs/rd_cnt [0]),
    .ZN(\u_regs/_0410_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0962_  (.A1(\u_regs/_0410_ ),
    .A2(\u_regs/net31 ),
    .A3(\u_regs/_0242_ ),
    .ZN(\u_regs/_0411_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0963_  (.A1(\u_regs/rd_cnt [5]),
    .A2(\u_regs/rd_cnt [6]),
    .A3(\u_regs/_0411_ ),
    .ZN(\u_regs/_0412_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0964_  (.A1(\u_regs/rd_cnt [5]),
    .A2(\u_regs/_0411_ ),
    .B(\u_regs/rd_cnt [6]),
    .ZN(\u_regs/_0413_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0965_  (.I(\u_regs/_0413_ ),
    .ZN(\u_regs/_0414_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0966_  (.A1(\u_regs/_0412_ ),
    .A2(\u_regs/_0414_ ),
    .ZN(\u_regs/_0415_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0967_  (.A1(\u_regs/net23 ),
    .A2(\u_regs/_0415_ ),
    .ZN(\u_regs/_0069_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0968_  (.A1(\u_regs/rd_cnt [5]),
    .A2(\u_regs/_0411_ ),
    .Z(\u_regs/_0416_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0969_  (.A1(\u_regs/net23 ),
    .A2(\u_regs/_0416_ ),
    .ZN(\u_regs/_0070_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0970_  (.A1(\u_regs/_0410_ ),
    .A2(\u_regs/net31 ),
    .ZN(\u_regs/_0417_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_0971_  (.A1(\u_regs/rd_cnt [1]),
    .A2(\u_regs/_0417_ ),
    .Z(\u_regs/_0418_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_0972_  (.A1(\u_regs/rd_cnt [3]),
    .A2(\u_regs/rd_cnt [2]),
    .A3(\u_regs/_0418_ ),
    .Z(\u_regs/_0419_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0973_  (.A1(\u_regs/rd_cnt [4]),
    .A2(\u_regs/_0419_ ),
    .ZN(\u_regs/_0420_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0974_  (.A1(\u_regs/_0411_ ),
    .A2(\u_regs/_0420_ ),
    .B(\u_regs/net23 ),
    .ZN(\u_regs/_0071_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0975_  (.I(\u_regs/net23 ),
    .ZN(\u_regs/_0421_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_0976_  (.A1(\u_regs/rd_cnt [2]),
    .A2(\u_regs/_0418_ ),
    .B(\u_regs/rd_cnt [3]),
    .ZN(\u_regs/_0422_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0977_  (.A1(\u_regs/_0421_ ),
    .A2(\u_regs/_0419_ ),
    .A3(\u_regs/_0422_ ),
    .ZN(\u_regs/_0072_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_0978_  (.A1(\u_regs/rd_cnt [2]),
    .A2(\u_regs/_0418_ ),
    .Z(\u_regs/_0423_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0979_  (.A1(\u_regs/net23 ),
    .A2(\u_regs/_0423_ ),
    .ZN(\u_regs/_0073_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0980_  (.A1(\u_regs/rd_cnt [1]),
    .A2(\u_regs/_0417_ ),
    .ZN(\u_regs/_0424_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0981_  (.A1(\u_regs/_0418_ ),
    .A2(\u_regs/_0424_ ),
    .B(\u_regs/net23 ),
    .ZN(\u_regs/_0074_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0982_  (.A1(\u_regs/rd_cnt [0]),
    .A2(\u_regs/_0247_ ),
    .ZN(\u_regs/_0425_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0983_  (.A1(\u_regs/_0417_ ),
    .A2(\u_regs/_0425_ ),
    .B(\u_regs/net23 ),
    .ZN(\u_regs/_0075_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_0984_  (.A1(\u_regs/net36 ),
    .A2(\u_regs/_0396_ ),
    .ZN(\u_regs/_0426_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_0985_  (.A1(\u_regs/_0398_ ),
    .A2(\u_regs/_0399_ ),
    .A3(\u_regs/_0426_ ),
    .ZN(\u_regs/_0076_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0986_  (.I(\u_regs/ttb_cnt [15]),
    .ZN(\u_regs/_0427_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_0988_  (.I(\u_regs/ttb_cnt [12]),
    .ZN(\u_regs/_0429_ ));
 gf180mcu_fd_sc_mcu7t5v0__and4_2 \u_regs/_0989_  (.A1(\u_regs/ttb_cnt [9]),
    .A2(\u_regs/ttb_cnt [8]),
    .A3(\u_regs/ttb_cnt [7]),
    .A4(\u_regs/_0252_ ),
    .Z(\u_regs/_0430_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_2 \u_regs/_0990_  (.A1(\u_regs/ttb_cnt [10]),
    .A2(\u_regs/ttb_cnt [11]),
    .A3(\u_regs/net28 ),
    .A4(\u_regs/_0430_ ),
    .ZN(\u_regs/_0431_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_2 \u_regs/_0991_  (.A1(\u_regs/_0431_ ),
    .A2(\u_regs/_0429_ ),
    .ZN(\u_regs/_0432_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_0992_  (.A1(\u_regs/net38 ),
    .A2(\u_regs/ttb_cnt [14]),
    .A3(\u_regs/_0432_ ),
    .ZN(\u_regs/_0433_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_0993_  (.A1(\u_regs/_0432_ ),
    .A2(\u_regs/ttb_cnt [14]),
    .A3(\u_regs/ttb_cnt [15]),
    .A4(\u_regs/net38 ),
    .ZN(\u_regs/_0434_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0994_  (.A1(\u_regs/_0249_ ),
    .A2(\u_regs/net24 ),
    .ZN(\u_regs/_0435_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0995_  (.A1(\u_regs/_0434_ ),
    .A2(\u_regs/_0435_ ),
    .ZN(\u_regs/_0436_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_0996_  (.A1(\u_regs/_0427_ ),
    .A2(\u_regs/_0433_ ),
    .B(\u_regs/_0436_ ),
    .ZN(\u_regs/_0077_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0997_  (.A1(\u_regs/ttb_cnt [14]),
    .A2(\u_regs/_0435_ ),
    .ZN(\u_regs/_0437_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_0998_  (.A1(\u_regs/net38 ),
    .A2(\u_regs/_0432_ ),
    .ZN(\u_regs/_0438_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_0999_  (.I0(\u_regs/ttb_cnt [14]),
    .I1(\u_regs/_0437_ ),
    .S(\u_regs/_0438_ ),
    .Z(\u_regs/_0439_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1000_  (.I(\u_regs/_0439_ ),
    .ZN(\u_regs/_0078_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1001_  (.A1(\u_regs/net38 ),
    .A2(\u_regs/_0435_ ),
    .B(\u_regs/_0432_ ),
    .ZN(\u_regs/_0440_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1002_  (.A1(\u_regs/net38 ),
    .A2(\u_regs/_0432_ ),
    .B(\u_regs/_0440_ ),
    .ZN(\u_regs/_0079_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1003_  (.A1(\u_regs/ttb_cnt [12]),
    .A2(\u_regs/_0435_ ),
    .ZN(\u_regs/_0441_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1004_  (.A1(\u_regs/_0431_ ),
    .A2(\u_regs/_0441_ ),
    .B(\u_regs/_0432_ ),
    .ZN(\u_regs/_0080_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_1005_  (.A1(\u_regs/ttb_cnt [10]),
    .A2(\u_regs/_0430_ ),
    .Z(\u_regs/_0442_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1006_  (.A1(\u_regs/ttb_cnt [11]),
    .A2(\u_regs/_0442_ ),
    .Z(\u_regs/_0443_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1007_  (.A1(\u_regs/ttb_cnt [11]),
    .A2(\u_regs/_0263_ ),
    .B1(\u_regs/_0443_ ),
    .B2(\u_regs/net28 ),
    .ZN(\u_regs/_0444_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1008_  (.I(\u_regs/_0444_ ),
    .ZN(\u_regs/_0081_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1009_  (.A1(\u_regs/cs_d ),
    .A2(\u_regs/net34 ),
    .A3(\u_regs/_0273_ ),
    .ZN(\u_regs/_0445_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1010_  (.A1(\u_regs/bitcnt [3]),
    .A2(\u_regs/_0445_ ),
    .ZN(\u_regs/_0446_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1011_  (.I0(\u_regs/dat [5]),
    .I1(\u_regs/dat [6]),
    .S(\u_regs/_0446_ ),
    .Z(\u_regs/_0082_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1012_  (.I0(\u_regs/dat [4]),
    .I1(\u_regs/dat [5]),
    .S(\u_regs/_0446_ ),
    .Z(\u_regs/_0083_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1013_  (.I0(\u_regs/dat [3]),
    .I1(\u_regs/dat [4]),
    .S(\u_regs/_0446_ ),
    .Z(\u_regs/_0084_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1014_  (.I0(\u_regs/dat [2]),
    .I1(\u_regs/dat [3]),
    .S(\u_regs/_0446_ ),
    .Z(\u_regs/_0085_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1015_  (.I0(\u_regs/dat [1]),
    .I1(\u_regs/dat [2]),
    .S(\u_regs/_0446_ ),
    .Z(\u_regs/_0086_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1016_  (.I0(\u_regs/net41 ),
    .I1(\u_regs/dat [1]),
    .S(\u_regs/_0446_ ),
    .Z(\u_regs/_0087_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_1017_  (.A1(\u_regs/_0223_ ),
    .A2(\u_regs/_0224_ ),
    .A3(\u_regs/_0225_ ),
    .Z(\u_regs/_0447_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1018_  (.A1(\u_regs/net38 ),
    .A2(\u_regs/net40 ),
    .A3(\u_regs/_0447_ ),
    .ZN(\u_regs/_0448_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1019_  (.A1(\u_regs/_0229_ ),
    .A2(\u_regs/_0448_ ),
    .ZN(\u_regs/_0449_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai211_1 \u_regs/_1020_  (.A1(\u_regs/net38 ),
    .A2(\u_regs/_0447_ ),
    .B(\u_regs/net28 ),
    .C(\u_regs/bd_2 ),
    .ZN(\u_regs/_0450_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1021_  (.I(\u_regs/_0450_ ),
    .ZN(\u_regs/_0451_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1022_  (.A1(\u_regs/ttb_cnt [14]),
    .A2(\u_regs/_0449_ ),
    .A3(\u_regs/_0451_ ),
    .ZN(\u_regs/_0452_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_1023_  (.A1(\u_regs/ttb_cnt [15]),
    .A2(\u_regs/_0452_ ),
    .Z(\u_regs/_0453_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_1024_  (.A1(\u_regs/_0237_ ),
    .A2(\u_regs/_0269_ ),
    .Z(\u_regs/_0454_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1025_  (.A1(\u_regs/ttb_cnt [15]),
    .A2(\u_regs/_0452_ ),
    .B(\u_regs/_0454_ ),
    .ZN(\u_regs/_0455_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1027_  (.A1(\u_regs/ttb_time [15]),
    .A2(\u_regs/_0270_ ),
    .ZN(\u_regs/_0457_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1028_  (.A1(\u_regs/_0453_ ),
    .A2(\u_regs/_0455_ ),
    .B(\u_regs/_0457_ ),
    .ZN(\u_regs/_0088_ ));
 gf180mcu_fd_sc_mcu7t5v0__or4_4 \u_regs/_1029_  (.A1(\u_regs/pw_cnt [0]),
    .A2(\u_regs/pw_cnt [1]),
    .A3(\u_regs/pw_cnt [2]),
    .A4(\u_regs/pw_cnt [3]),
    .Z(\u_regs/_0458_ ));
 gf180mcu_fd_sc_mcu7t5v0__or4_4 \u_regs/_1030_  (.A1(\u_regs/pw_cnt [4]),
    .A2(\u_regs/pw_cnt [5]),
    .A3(\u_regs/_0138_ ),
    .A4(\u_regs/_0458_ ),
    .Z(\u_regs/_0459_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_4 \u_regs/_1031_  (.A1(\u_regs/pw_cnt [9]),
    .A2(\u_regs/pw_cnt [10]),
    .A3(\u_regs/_0459_ ),
    .ZN(\u_regs/_0460_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1032_  (.I(\u_regs/_0460_ ),
    .ZN(\u_regs/_0461_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_2 \u_regs/_1033_  (.A1(\u_regs/pw_cnt [11]),
    .A2(\u_regs/pw_cnt [12]),
    .A3(\u_regs/_0461_ ),
    .ZN(\u_regs/_0462_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_1034_  (.A1(prog_en32),
    .A2(\u_regs/_0142_ ),
    .A3(\u_regs/_0462_ ),
    .ZN(\u_regs/_0463_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_1035_  (.A1(pump_en33),
    .A2(\u_regs/_0187_ ),
    .A3(\u_regs/_0232_ ),
    .ZN(\u_regs/_0464_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1036_  (.I0(\u_regs/pw_r [15]),
    .I1(\u_regs/pw_cnt [15]),
    .S(\u_regs/_0464_ ),
    .Z(\u_regs/_0465_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1037_  (.A1(\u_regs/_0465_ ),
    .A2(\u_regs/_0463_ ),
    .ZN(\u_regs/_0466_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1038_  (.A1(\u_regs/pw_cnt [15]),
    .A2(\u_regs/_0463_ ),
    .B(\u_regs/_0466_ ),
    .ZN(\u_regs/_0089_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1039_  (.I0(\u_regs/mosi_2 ),
    .I1(\u_regs/net41 ),
    .S(\u_regs/_0446_ ),
    .Z(\u_regs/_0090_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1040_  (.I(\u_regs/ttb_cnt [10]),
    .ZN(\u_regs/_0467_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1041_  (.A1(\u_regs/_0467_ ),
    .A2(\u_regs/_0430_ ),
    .Z(\u_regs/_0468_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai22_1 \u_regs/_1042_  (.A1(\u_regs/_0467_ ),
    .A2(\u_regs/_0256_ ),
    .B1(\u_regs/_0468_ ),
    .B2(\u_regs/_0249_ ),
    .ZN(\u_regs/_0091_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1043_  (.A1(\u_regs/ttb_cnt [9]),
    .A2(\u_regs/_0263_ ),
    .ZN(\u_regs/_0469_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1044_  (.A1(\u_regs/ttb_cnt [8]),
    .A2(\u_regs/_0254_ ),
    .B(\u_regs/ttb_cnt [9]),
    .ZN(\u_regs/_0470_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_1045_  (.A1(\u_regs/_0249_ ),
    .A2(\u_regs/_0430_ ),
    .A3(\u_regs/_0470_ ),
    .Z(\u_regs/_0471_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1046_  (.A1(\u_regs/_0469_ ),
    .A2(\u_regs/_0471_ ),
    .ZN(\u_regs/_0092_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1047_  (.I(\u_regs/pw_cnt [13]),
    .ZN(\u_regs/_0472_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_1048_  (.A1(prog_en32),
    .A2(\u_regs/_0472_ ),
    .A3(\u_regs/_0462_ ),
    .ZN(\u_regs/_0473_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_1049_  (.A1(\u_regs/pw_cnt [14]),
    .A2(\u_regs/_0464_ ),
    .A3(\u_regs/_0473_ ),
    .ZN(\u_regs/_0474_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1050_  (.A1(\u_regs/pw_r [14]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0475_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_1051_  (.A1(\u_regs/_0463_ ),
    .A2(\u_regs/_0474_ ),
    .A3(\u_regs/_0475_ ),
    .ZN(\u_regs/_0093_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1052_  (.I(\u_regs/pw_r [13]),
    .ZN(\u_regs/_0476_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_2 \u_regs/_1053_  (.A1(prog_en32),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0477_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1054_  (.A1(\u_regs/_0136_ ),
    .A2(\u_regs/_0462_ ),
    .ZN(\u_regs/_0478_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1055_  (.A1(\u_regs/_0477_ ),
    .A2(\u_regs/_0478_ ),
    .B(\u_regs/pw_cnt [13]),
    .ZN(\u_regs/_0479_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai211_1 \u_regs/_1056_  (.A1(\u_regs/_0476_ ),
    .A2(\u_regs/_0255_ ),
    .B(\u_regs/_0473_ ),
    .C(\u_regs/_0479_ ),
    .ZN(\u_regs/_0094_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1057_  (.A1(\u_regs/pw_r [12]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0480_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1059_  (.A1(\u_regs/pw_cnt [11]),
    .A2(\u_regs/_0461_ ),
    .ZN(\u_regs/_0482_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1060_  (.A1(\u_regs/pw_cnt [12]),
    .A2(\u_regs/_0482_ ),
    .Z(\u_regs/_0483_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1061_  (.A1(\u_regs/pw_cnt [12]),
    .A2(\u_regs/_0477_ ),
    .B1(\u_regs/_0483_ ),
    .B2(prog_en32),
    .ZN(\u_regs/_0484_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1062_  (.A1(\u_regs/_0480_ ),
    .A2(\u_regs/_0484_ ),
    .ZN(\u_regs/_0095_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1063_  (.A1(\u_regs/cs_2 ),
    .A2(\u_regs/_0272_ ),
    .A3(\u_regs/sck_2 ),
    .ZN(\u_regs/_0485_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1064_  (.A1(\u_regs/net37 ),
    .A2(\u_regs/net36 ),
    .ZN(\u_regs/_0486_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1065_  (.A1(\u_regs/rd_byte [3]),
    .A2(\u_regs/_0486_ ),
    .ZN(\u_regs/_0487_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1066_  (.A1(\u_regs/_0394_ ),
    .A2(\u_regs/net36 ),
    .ZN(\u_regs/_0488_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1067_  (.I0(\u_regs/rd_byte [1]),
    .I1(\u_regs/rd_byte [0]),
    .S(\u_regs/net37 ),
    .Z(\u_regs/_0489_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1068_  (.A1(\u_regs/rd_byte [2]),
    .A2(\u_regs/_0488_ ),
    .B1(\u_regs/_0489_ ),
    .B2(\u_regs/net36 ),
    .ZN(\u_regs/_0490_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_1069_  (.A1(\u_regs/net35 ),
    .A2(\u_regs/_0487_ ),
    .A3(\u_regs/_0490_ ),
    .ZN(\u_regs/_0491_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_1070_  (.A1(\u_regs/net37 ),
    .A2(\u_regs/rd_byte [5]),
    .Z(\u_regs/_0492_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai211_1 \u_regs/_1071_  (.A1(\u_regs/_0394_ ),
    .A2(\u_regs/rd_byte [4]),
    .B(\u_regs/_0492_ ),
    .C(\u_regs/net36 ),
    .ZN(\u_regs/_0493_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi221_1 \u_regs/_1072_  (.A1(\u_regs/rd_byte [7]),
    .A2(\u_regs/_0486_ ),
    .B1(\u_regs/_0488_ ),
    .B2(\u_regs/rd_byte [6]),
    .C(\u_regs/net35 ),
    .ZN(\u_regs/_0494_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1073_  (.I(\u_regs/bitcnt [3]),
    .ZN(\u_regs/_0495_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi211_1 \u_regs/_1074_  (.A1(\u_regs/_0493_ ),
    .A2(\u_regs/_0494_ ),
    .B(\u_regs/_0495_ ),
    .C(\u_regs/net34 ),
    .ZN(\u_regs/_0496_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1075_  (.A1(\u_regs/_0491_ ),
    .A2(\u_regs/_0496_ ),
    .ZN(\u_regs/_0497_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1076_  (.A1(\u_regs/_0485_ ),
    .A2(\u_regs/_0497_ ),
    .ZN(\u_regs/_0498_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai211_1 \u_regs/_1077_  (.A1(\u_regs/miso_r ),
    .A2(\u_regs/_0485_ ),
    .B(\u_regs/_0498_ ),
    .C(\u_regs/_0196_ ),
    .ZN(\u_regs/_0499_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1078_  (.I(\u_regs/_0499_ ),
    .ZN(\u_regs/_0096_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_1079_  (.A1(\u_regs/ttb_cnt [16]),
    .A2(\u_regs/_0434_ ),
    .A3(\u_regs/_0435_ ),
    .ZN(\u_regs/_0500_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1080_  (.A1(\u_regs/ttb_cnt [16]),
    .A2(\u_regs/_0434_ ),
    .B(\u_regs/_0500_ ),
    .ZN(\u_regs/_0097_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1081_  (.I0(\u_regs/ttb_end_det ),
    .I1(\u_regs/dat [1]),
    .S(\u_regs/_0404_ ),
    .Z(\u_regs/_0098_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1082_  (.I(\u_regs/net40 ),
    .ZN(\u_regs/_0501_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1083_  (.A1(\u_regs/net38 ),
    .A2(\u_regs/ttb_cnt [14]),
    .A3(\u_regs/ttb_cnt [15]),
    .ZN(\u_regs/_0502_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1084_  (.A1(\u_regs/ttb_cnt [2]),
    .A2(\u_regs/ttb_cnt [3]),
    .A3(\u_regs/ttb_cnt [12]),
    .ZN(\u_regs/_0503_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_1085_  (.A1(\u_regs/net39 ),
    .A2(\u_regs/_0501_ ),
    .A3(\u_regs/_0502_ ),
    .A4(\u_regs/_0503_ ),
    .ZN(\u_regs/_0504_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor4_1 \u_regs/_1086_  (.A1(\u_regs/_0223_ ),
    .A2(\u_regs/_0224_ ),
    .A3(\u_regs/_0228_ ),
    .A4(\u_regs/_0504_ ),
    .ZN(\u_regs/_0505_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1087_  (.A1(\u_regs/ttb_first ),
    .A2(\u_regs/_0228_ ),
    .B(\u_regs/_0505_ ),
    .ZN(\u_regs/_0506_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1088_  (.A1(\u_regs/_0357_ ),
    .A2(\u_regs/_0506_ ),
    .ZN(\u_regs/_0099_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1089_  (.A1(\u_regs/_0240_ ),
    .A2(\u_regs/_0412_ ),
    .Z(\u_regs/_0507_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1090_  (.A1(\u_regs/net23 ),
    .A2(\u_regs/_0507_ ),
    .ZN(\u_regs/_0100_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1091_  (.A1(\u_regs/pw_r [11]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0508_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1092_  (.A1(\u_regs/pw_cnt [11]),
    .A2(\u_regs/_0460_ ),
    .Z(\u_regs/_0509_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1093_  (.A1(\u_regs/pw_cnt [11]),
    .A2(\u_regs/_0477_ ),
    .B1(\u_regs/_0509_ ),
    .B2(prog_en32),
    .ZN(\u_regs/_0510_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1094_  (.A1(\u_regs/_0508_ ),
    .A2(\u_regs/_0510_ ),
    .ZN(\u_regs/_0101_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1095_  (.A1(\u_regs/pw_r [10]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0511_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1096_  (.A1(\u_regs/pw_cnt [9]),
    .A2(\u_regs/_0459_ ),
    .B(\u_regs/pw_cnt [10]),
    .ZN(\u_regs/_0512_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1097_  (.A1(\u_regs/_0461_ ),
    .A2(\u_regs/_0512_ ),
    .ZN(\u_regs/_0513_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1098_  (.A1(\u_regs/pw_cnt [10]),
    .A2(\u_regs/_0477_ ),
    .B1(\u_regs/_0513_ ),
    .B2(prog_en32),
    .ZN(\u_regs/_0514_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1099_  (.A1(\u_regs/_0511_ ),
    .A2(\u_regs/_0514_ ),
    .ZN(\u_regs/_0102_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1100_  (.A1(\u_regs/pw_cnt [9]),
    .A2(\u_regs/_0459_ ),
    .Z(\u_regs/_0515_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1101_  (.A1(\u_regs/pw_r [9]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0516_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1102_  (.A1(\u_regs/pw_cnt [9]),
    .A2(\u_regs/_0477_ ),
    .ZN(\u_regs/_0517_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai211_1 \u_regs/_1103_  (.A1(\u_regs/_0136_ ),
    .A2(\u_regs/_0515_ ),
    .B(\u_regs/_0516_ ),
    .C(\u_regs/_0517_ ),
    .ZN(\u_regs/_0103_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1104_  (.A1(\u_regs/pw_r [8]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0518_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_1105_  (.A1(\u_regs/pw_cnt [4]),
    .A2(\u_regs/pw_cnt [5]),
    .A3(\u_regs/_0458_ ),
    .Z(\u_regs/_0519_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai31_1 \u_regs/_1106_  (.A1(\u_regs/pw_cnt [6]),
    .A2(\u_regs/pw_cnt [7]),
    .A3(\u_regs/_0519_ ),
    .B(\u_regs/pw_cnt [8]),
    .ZN(\u_regs/_0520_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1107_  (.A1(\u_regs/_0459_ ),
    .A2(\u_regs/_0520_ ),
    .B(\u_regs/_0136_ ),
    .ZN(\u_regs/_0521_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1108_  (.A1(\u_regs/pw_cnt [8]),
    .A2(\u_regs/_0477_ ),
    .B(\u_regs/_0521_ ),
    .ZN(\u_regs/_0522_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1109_  (.A1(\u_regs/_0518_ ),
    .A2(\u_regs/_0522_ ),
    .ZN(\u_regs/_0104_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1110_  (.A1(\u_regs/pw_r [7]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0523_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1111_  (.A1(\u_regs/pw_cnt [6]),
    .A2(\u_regs/_0519_ ),
    .ZN(\u_regs/_0524_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1112_  (.A1(\u_regs/pw_cnt [7]),
    .A2(\u_regs/_0524_ ),
    .Z(\u_regs/_0525_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1113_  (.A1(\u_regs/pw_cnt [7]),
    .A2(\u_regs/_0477_ ),
    .B1(\u_regs/_0525_ ),
    .B2(prog_en32),
    .ZN(\u_regs/_0526_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1114_  (.A1(\u_regs/_0523_ ),
    .A2(\u_regs/_0526_ ),
    .ZN(\u_regs/_0105_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1115_  (.A1(\u_regs/_0136_ ),
    .A2(\u_regs/_0519_ ),
    .B(\u_regs/pw_cnt [6]),
    .ZN(\u_regs/_0527_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1116_  (.A1(\u_regs/pw_r [6]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0528_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1117_  (.A1(prog_en32),
    .A2(\u_regs/_0524_ ),
    .ZN(\u_regs/_0529_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai211_1 \u_regs/_1118_  (.A1(\u_regs/net25 ),
    .A2(\u_regs/_0527_ ),
    .B(\u_regs/_0528_ ),
    .C(\u_regs/_0529_ ),
    .ZN(\u_regs/_0106_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1119_  (.I0(\u_regs/dat [6]),
    .I1(\u_regs/dat [7]),
    .S(\u_regs/_0446_ ),
    .Z(\u_regs/_0107_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_1120_  (.A1(\u_regs/_0247_ ),
    .A2(\u_regs/_0243_ ),
    .Z(\u_regs/_0530_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_1 \u_regs/_1121_  (.I0(\u_regs/sns_2 ),
    .I1(\u_regs/rdata ),
    .S(\u_regs/_0530_ ),
    .Z(\u_regs/_0108_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1122_  (.A1(\u_regs/pw_r [5]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0531_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1123_  (.A1(\u_regs/pw_cnt [4]),
    .A2(\u_regs/_0458_ ),
    .B(\u_regs/pw_cnt [5]),
    .ZN(\u_regs/_0532_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1124_  (.A1(\u_regs/_0519_ ),
    .A2(\u_regs/_0532_ ),
    .ZN(\u_regs/_0533_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1125_  (.A1(\u_regs/pw_cnt [5]),
    .A2(\u_regs/_0477_ ),
    .B1(\u_regs/_0533_ ),
    .B2(prog_en32),
    .ZN(\u_regs/_0534_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1126_  (.A1(\u_regs/_0531_ ),
    .A2(\u_regs/_0534_ ),
    .ZN(\u_regs/_0109_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_1127_  (.A1(\u_regs/_0136_ ),
    .A2(\u_regs/pw_cnt [4]),
    .A3(\u_regs/_0458_ ),
    .Z(\u_regs/_0535_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai211_1 \u_regs/_1128_  (.A1(\u_regs/_0136_ ),
    .A2(\u_regs/_0458_ ),
    .B(\u_regs/_0464_ ),
    .C(\u_regs/pw_cnt [4]),
    .ZN(\u_regs/_0536_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1129_  (.A1(\u_regs/pw_r [4]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0537_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand3_1 \u_regs/_1130_  (.A1(\u_regs/_0535_ ),
    .A2(\u_regs/_0536_ ),
    .A3(\u_regs/_0537_ ),
    .ZN(\u_regs/_0110_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1131_  (.A1(\u_regs/pw_r [3]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0538_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai31_1 \u_regs/_1132_  (.A1(\u_regs/pw_cnt [0]),
    .A2(\u_regs/pw_cnt [1]),
    .A3(\u_regs/pw_cnt [2]),
    .B(\u_regs/pw_cnt [3]),
    .ZN(\u_regs/_0539_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1133_  (.A1(\u_regs/_0458_ ),
    .A2(\u_regs/_0539_ ),
    .ZN(\u_regs/_0540_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1134_  (.A1(\u_regs/pw_cnt [3]),
    .A2(\u_regs/_0477_ ),
    .B1(\u_regs/_0540_ ),
    .B2(prog_en32),
    .ZN(\u_regs/_0541_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1135_  (.A1(\u_regs/_0538_ ),
    .A2(\u_regs/_0541_ ),
    .ZN(\u_regs/_0111_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1136_  (.A1(\u_regs/_0228_ ),
    .A2(\u_regs/_0268_ ),
    .B(\u_regs/ttb_cens ),
    .ZN(\u_regs/_0542_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1137_  (.A1(\u_regs/_0357_ ),
    .A2(\u_regs/_0542_ ),
    .ZN(\u_regs/_0112_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1138_  (.A1(\u_regs/pw_r [2]),
    .A2(\u_regs/net25 ),
    .ZN(\u_regs/_0543_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1139_  (.A1(\u_regs/pw_cnt [0]),
    .A2(\u_regs/pw_cnt [1]),
    .ZN(\u_regs/_0544_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1140_  (.A1(\u_regs/pw_cnt [2]),
    .A2(\u_regs/_0544_ ),
    .Z(\u_regs/_0545_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1141_  (.A1(\u_regs/pw_cnt [2]),
    .A2(\u_regs/_0477_ ),
    .B1(\u_regs/_0545_ ),
    .B2(prog_en32),
    .ZN(\u_regs/_0546_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1142_  (.A1(\u_regs/_0543_ ),
    .A2(\u_regs/_0546_ ),
    .ZN(\u_regs/_0113_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1143_  (.A1(\u_regs/pw_cnt [0]),
    .A2(\u_regs/pw_cnt [1]),
    .Z(\u_regs/_0547_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1144_  (.A1(\u_regs/pw_r [1]),
    .A2(\u_regs/net25 ),
    .B1(\u_regs/_0477_ ),
    .B2(\u_regs/pw_cnt [1]),
    .ZN(\u_regs/_0548_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1145_  (.A1(\u_regs/_0136_ ),
    .A2(\u_regs/_0547_ ),
    .B(\u_regs/_0548_ ),
    .ZN(\u_regs/_0114_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1146_  (.A1(\u_regs/pw_r [0]),
    .A2(\u_regs/net25 ),
    .B1(\u_regs/_0477_ ),
    .B2(\u_regs/pw_cnt [0]),
    .ZN(\u_regs/_0549_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1147_  (.A1(\u_regs/pw_cnt [0]),
    .A2(\u_regs/_0136_ ),
    .B(\u_regs/_0549_ ),
    .ZN(\u_regs/_0115_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_2 \u_regs/_1148_  (.A1(\u_regs/_0237_ ),
    .A2(\u_regs/_0269_ ),
    .ZN(\u_regs/_0550_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1150_  (.A1(\u_regs/_0449_ ),
    .A2(\u_regs/_0451_ ),
    .ZN(\u_regs/_0552_ ));
 gf180mcu_fd_sc_mcu7t5v0__xnor2_1 \u_regs/_1151_  (.A1(\u_regs/ttb_cnt [14]),
    .A2(\u_regs/_0552_ ),
    .ZN(\u_regs/_0553_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1152_  (.A1(\u_regs/ttb_time [14]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0554_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1153_  (.A1(\u_regs/_0550_ ),
    .A2(\u_regs/_0553_ ),
    .B(\u_regs/_0554_ ),
    .ZN(\u_regs/_0116_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1154_  (.A1(\u_regs/net40 ),
    .A2(\u_regs/_0447_ ),
    .B(\u_regs/net38 ),
    .ZN(\u_regs/_0555_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_1155_  (.A1(\u_regs/_0449_ ),
    .A2(\u_regs/_0555_ ),
    .Z(\u_regs/_0556_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1156_  (.A1(\u_regs/net38 ),
    .A2(\u_regs/_0447_ ),
    .B(\u_regs/_0450_ ),
    .ZN(\u_regs/_0557_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1157_  (.A1(\u_regs/ttb_time [13]),
    .A2(\u_regs/_0270_ ),
    .ZN(\u_regs/_0558_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai31_2 \u_regs/_1158_  (.A1(\u_regs/_0550_ ),
    .A2(\u_regs/_0556_ ),
    .A3(\u_regs/_0557_ ),
    .B(\u_regs/_0558_ ),
    .ZN(\u_regs/_0117_ ));
 gf180mcu_fd_sc_mcu7t5v0__or3_1 \u_regs/_1159_  (.A1(\u_regs/ttb_cnt [2]),
    .A2(\u_regs/ttb_cnt [3]),
    .A3(\u_regs/net39 ),
    .Z(\u_regs/_0559_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_2 \u_regs/_1160_  (.A1(\u_regs/net40 ),
    .A2(\u_regs/_0228_ ),
    .Z(\u_regs/_0560_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_1 \u_regs/_1161_  (.A1(\u_regs/_0559_ ),
    .A2(\u_regs/_0560_ ),
    .Z(\u_regs/_0561_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1162_  (.A1(\u_regs/_0223_ ),
    .A2(\u_regs/_0224_ ),
    .A3(\u_regs/_0561_ ),
    .ZN(\u_regs/_0562_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_1163_  (.A1(\u_regs/ttb_cnt [12]),
    .A2(\u_regs/_0562_ ),
    .Z(\u_regs/_0563_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1164_  (.A1(\u_regs/ttb_cnt [12]),
    .A2(\u_regs/_0562_ ),
    .B(\u_regs/_0454_ ),
    .ZN(\u_regs/_0564_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1165_  (.A1(\u_regs/ttb_time [12]),
    .A2(\u_regs/_0270_ ),
    .ZN(\u_regs/_0565_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1166_  (.A1(\u_regs/_0563_ ),
    .A2(\u_regs/_0564_ ),
    .B(\u_regs/_0565_ ),
    .ZN(\u_regs/_0118_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1167_  (.I(\u_regs/ttb_cnt [8]),
    .ZN(\u_regs/_0566_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1168_  (.A1(\u_regs/ttb_cnt [5]),
    .A2(\u_regs/ttb_cnt [4]),
    .A3(\u_regs/_0559_ ),
    .ZN(\u_regs/_0567_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand4_1 \u_regs/_1169_  (.A1(\u_regs/_0566_ ),
    .A2(\u_regs/_0260_ ),
    .A3(\u_regs/_0257_ ),
    .A4(\u_regs/_0567_ ),
    .ZN(\u_regs/_0568_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1170_  (.A1(\u_regs/ttb_cnt [9]),
    .A2(\u_regs/_0560_ ),
    .A3(\u_regs/_0568_ ),
    .ZN(\u_regs/_0569_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1171_  (.A1(\u_regs/_0467_ ),
    .A2(\u_regs/_0569_ ),
    .ZN(\u_regs/_0570_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1172_  (.A1(\u_regs/ttb_cnt [11]),
    .A2(\u_regs/_0570_ ),
    .B(\u_regs/_0562_ ),
    .ZN(\u_regs/_0571_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1173_  (.A1(\u_regs/ttb_time [11]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0572_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1174_  (.A1(\u_regs/net20 ),
    .A2(\u_regs/_0571_ ),
    .B(\u_regs/_0572_ ),
    .ZN(\u_regs/_0119_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1175_  (.A1(\u_regs/_0467_ ),
    .A2(\u_regs/_0569_ ),
    .Z(\u_regs/_0573_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1176_  (.A1(\u_regs/ttb_time [10]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0574_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1177_  (.A1(\u_regs/net20 ),
    .A2(\u_regs/_0573_ ),
    .B(\u_regs/_0574_ ),
    .ZN(\u_regs/_0120_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1178_  (.A1(\u_regs/_0560_ ),
    .A2(\u_regs/_0568_ ),
    .ZN(\u_regs/_0575_ ));
 gf180mcu_fd_sc_mcu7t5v0__xnor2_1 \u_regs/_1179_  (.A1(\u_regs/ttb_cnt [9]),
    .A2(\u_regs/_0575_ ),
    .ZN(\u_regs/_0576_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1180_  (.A1(\u_regs/ttb_time [9]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0577_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1181_  (.A1(\u_regs/net20 ),
    .A2(\u_regs/_0576_ ),
    .B(\u_regs/_0577_ ),
    .ZN(\u_regs/_0121_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1182_  (.A1(\u_regs/_0222_ ),
    .A2(\u_regs/_0227_ ),
    .B(\u_regs/net40 ),
    .ZN(\u_regs/_0578_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1183_  (.A1(\u_regs/_0578_ ),
    .A2(\u_regs/_0567_ ),
    .ZN(\u_regs/_0579_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1184_  (.A1(\u_regs/ttb_cnt [6]),
    .A2(\u_regs/ttb_cnt [7]),
    .A3(\u_regs/_0579_ ),
    .ZN(\u_regs/_0580_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_1185_  (.A1(\u_regs/ttb_cnt [8]),
    .A2(\u_regs/_0580_ ),
    .Z(\u_regs/_0581_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1186_  (.A1(\u_regs/ttb_cnt [8]),
    .A2(\u_regs/_0580_ ),
    .B(\u_regs/_0454_ ),
    .ZN(\u_regs/_0582_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1187_  (.A1(\u_regs/ttb_time [8]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0583_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1188_  (.A1(\u_regs/_0581_ ),
    .A2(\u_regs/_0582_ ),
    .B(\u_regs/_0583_ ),
    .ZN(\u_regs/_0122_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1189_  (.A1(\u_regs/ttb_cnt [6]),
    .A2(\u_regs/_0579_ ),
    .ZN(\u_regs/_0584_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1190_  (.A1(\u_regs/ttb_cnt [7]),
    .A2(\u_regs/_0584_ ),
    .Z(\u_regs/_0585_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_2 \u_regs/_1191_  (.A1(\u_regs/ttb_time [7]),
    .A2(\u_regs/net44 ),
    .B1(\u_regs/_0454_ ),
    .B2(\u_regs/_0585_ ),
    .ZN(\u_regs/_0586_ ));
 gf180mcu_fd_sc_mcu7t5v0__inv_1 \u_regs/_1192_  (.I(\u_regs/_0586_ ),
    .ZN(\u_regs/_0123_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1193_  (.A1(\u_regs/ttb_cnt [6]),
    .A2(\u_regs/_0579_ ),
    .Z(\u_regs/_0587_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1194_  (.A1(\u_regs/ttb_time [6]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0588_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1195_  (.A1(\u_regs/net20 ),
    .A2(\u_regs/_0587_ ),
    .B(\u_regs/_0588_ ),
    .ZN(\u_regs/_0124_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_1196_  (.A1(\u_regs/ttb_time [5]),
    .A2(\u_regs/_0270_ ),
    .Z(\u_regs/_0589_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1197_  (.A1(\u_regs/ttb_cnt [4]),
    .A2(\u_regs/_0561_ ),
    .B(\u_regs/ttb_cnt [5]),
    .ZN(\u_regs/_0590_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1198_  (.A1(\u_regs/_0579_ ),
    .A2(\u_regs/_0590_ ),
    .B(\u_regs/_0550_ ),
    .ZN(\u_regs/_0591_ ));
 gf180mcu_fd_sc_mcu7t5v0__or2_2 \u_regs/_1199_  (.A1(\u_regs/_0589_ ),
    .A2(\u_regs/_0591_ ),
    .Z(\u_regs/_0125_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1200_  (.A1(\u_regs/ttb_cnt [4]),
    .A2(\u_regs/_0561_ ),
    .Z(\u_regs/_0592_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1201_  (.A1(\u_regs/ttb_time [4]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0593_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1202_  (.A1(\u_regs/net20 ),
    .A2(\u_regs/_0592_ ),
    .B(\u_regs/_0593_ ),
    .ZN(\u_regs/_0126_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai31_1 \u_regs/_1203_  (.A1(\u_regs/ttb_cnt [2]),
    .A2(\u_regs/net39 ),
    .A3(\u_regs/_0560_ ),
    .B(\u_regs/ttb_cnt [3]),
    .ZN(\u_regs/_0594_ ));
 gf180mcu_fd_sc_mcu7t5v0__and2_1 \u_regs/_1204_  (.A1(\u_regs/_0561_ ),
    .A2(\u_regs/_0594_ ),
    .Z(\u_regs/_0595_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1205_  (.A1(\u_regs/ttb_time [3]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0596_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1206_  (.A1(\u_regs/net20 ),
    .A2(\u_regs/_0595_ ),
    .B(\u_regs/_0596_ ),
    .ZN(\u_regs/_0127_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1207_  (.A1(\u_regs/net39 ),
    .A2(\u_regs/_0560_ ),
    .ZN(\u_regs/_0597_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1208_  (.A1(\u_regs/_0330_ ),
    .A2(\u_regs/_0597_ ),
    .Z(\u_regs/_0598_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1209_  (.A1(\u_regs/ttb_time [2]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0599_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1210_  (.A1(\u_regs/_0550_ ),
    .A2(\u_regs/_0598_ ),
    .B(\u_regs/_0599_ ),
    .ZN(\u_regs/_0128_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1211_  (.A1(\u_regs/net39 ),
    .A2(\u_regs/_0560_ ),
    .Z(\u_regs/_0600_ ));
 gf180mcu_fd_sc_mcu7t5v0__nand2_1 \u_regs/_1212_  (.A1(\u_regs/ttb_time [1]),
    .A2(\u_regs/net44 ),
    .ZN(\u_regs/_0601_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1213_  (.A1(\u_regs/_0550_ ),
    .A2(\u_regs/_0600_ ),
    .B(\u_regs/_0601_ ),
    .ZN(\u_regs/_0129_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1214_  (.A1(\u_regs/net40 ),
    .A2(\u_regs/_0228_ ),
    .ZN(\u_regs/_0602_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor3_1 \u_regs/_1215_  (.A1(\u_regs/_0357_ ),
    .A2(\u_regs/_0560_ ),
    .A3(\u_regs/_0602_ ),
    .ZN(\u_regs/_0603_ ));
 gf180mcu_fd_sc_mcu7t5v0__mux2_2 \u_regs/_1216_  (.I0(\u_regs/_0603_ ),
    .I1(\u_regs/ttb_time [0]),
    .S(\u_regs/net44 ),
    .Z(\u_regs/_0130_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1217_  (.I(\u_regs/read_valid ),
    .ZN(\u_regs/_0604_ ));
 gf180mcu_fd_sc_mcu7t5v0__oai21_1 \u_regs/_1218_  (.A1(\u_regs/_0604_ ),
    .A2(\u_regs/net23 ),
    .B(\u_regs/_0530_ ),
    .ZN(\u_regs/_0131_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1219_  (.A1(\u_regs/ttb_cnt [8]),
    .A2(\u_regs/_0254_ ),
    .Z(\u_regs/_0605_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi22_1 \u_regs/_1220_  (.A1(\u_regs/ttb_cnt [8]),
    .A2(\u_regs/_0263_ ),
    .B1(\u_regs/_0605_ ),
    .B2(\u_regs/net28 ),
    .ZN(\u_regs/_0606_ ));
 gf180mcu_fd_sc_mcu7t5v0__clkinv_1 \u_regs/_1221_  (.I(\u_regs/_0606_ ),
    .ZN(\u_regs/_0132_ ));
 gf180mcu_fd_sc_mcu7t5v0__xor2_1 \u_regs/_1222_  (.A1(\u_regs/net34 ),
    .A2(\u_regs/_0400_ ),
    .Z(\u_regs/_0607_ ));
 gf180mcu_fd_sc_mcu7t5v0__nor2_1 \u_regs/_1223_  (.A1(\u_regs/_0398_ ),
    .A2(\u_regs/_0607_ ),
    .ZN(\u_regs/_0133_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1224_  (.A1(prog_en32),
    .A2(\u_regs/_0144_ ),
    .B(\u_regs/prog_done ),
    .ZN(\u_regs/_0608_ ));
 gf180mcu_fd_sc_mcu7t5v0__aoi21_1 \u_regs/_1225_  (.A1(\u_regs/_0230_ ),
    .A2(\u_regs/_0608_ ),
    .B(\u_regs/net22 ),
    .ZN(\u_regs/_0134_ ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1226_  (.D(\u_regs/_0131_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/read_valid ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1227_  (.D(\u_regs/_0006_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(\u_regs/ttb_run ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1228_  (.D(\u_regs/_0043_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(col_sel[0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1229_  (.D(\u_regs/_0010_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(col_sel[1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1230_  (.D(\u_regs/_0020_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/ttb_drain ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1231_  (.D(\u_regs/_0026_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_8_0_clk),
    .Q(\u_regs/ttb_lat ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1232_  (.D(\u_regs/_0032_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/perr ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1233_  (.D(\u_regs/_0031_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_4_0_clk),
    .Q(\u_regs/arm_cnt [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1234_  (.D(\u_regs/_0030_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_4_0_clk),
    .Q(\u_regs/arm_cnt [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1235_  (.D(\u_regs/_0029_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_4_0_clk),
    .Q(\u_regs/arm_cnt [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1236_  (.D(\u_regs/_0028_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_4_0_clk),
    .Q(\u_regs/arm_cnt [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1237_  (.D(\u_regs/_0027_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/arm_cnt [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1238_  (.D(\u_regs/_0025_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/arm_cnt [5]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1239_  (.D(\u_regs/_0024_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/arm_cnt [6]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1240_  (.D(\u_regs/_0023_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/arm_cnt [7]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1241_  (.D(\u_regs/_0022_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/arm_cnt [8]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1242_  (.D(\u_regs/_0021_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_0_0_clk),
    .Q(\u_regs/arm_cnt [9]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1243_  (.D(\u_regs/_0019_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_0_0_clk),
    .Q(\u_regs/arm_cnt [10]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1244_  (.D(\u_regs/_0018_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_0_0_clk),
    .Q(\u_regs/arm_cnt [11]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1245_  (.D(\u_regs/_0033_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_0_0_clk),
    .Q(\u_regs/arm_cnt [12]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1246_  (.D(\u_regs/_0017_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(row_sel[0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1247_  (.D(\u_regs/_0037_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(row_sel[1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1248_  (.D(\u_regs/_0015_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(\u_regs/cmd [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1249_  (.D(\u_regs/_0014_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(\u_regs/cmd [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1250_  (.D(\u_regs/_0013_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_14_0_clk),
    .Q(\u_regs/cmd [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1251_  (.D(\u_regs/_0012_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_14_0_clk),
    .Q(\u_regs/cmd [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1252_  (.D(\u_regs/_0009_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_12_0_clk),
    .Q(\u_regs/cmd [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1253_  (.D(\u_regs/_0008_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/cmd [5]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1254_  (.D(\u_regs/_0007_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/cmd [6]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1255_  (.D(\u_regs/_0040_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/cmd [7]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1256_  (.D(\u_regs/_0045_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(\u_regs/ttb_det ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1257_  (.D(\u_regs/_0054_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(\u_regs/ttb_en ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1258_  (.D(\u_regs/_0130_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(\u_regs/ttb_time [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1259_  (.D(\u_regs/_0129_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_3_0_clk),
    .Q(\u_regs/ttb_time [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1260_  (.D(\u_regs/_0128_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(\u_regs/ttb_time [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1261_  (.D(\u_regs/_0127_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_3_0_clk),
    .Q(\u_regs/ttb_time [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1262_  (.D(\u_regs/_0126_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_3_0_clk),
    .Q(\u_regs/ttb_time [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1263_  (.D(\u_regs/_0125_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_time [5]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1264_  (.D(\u_regs/_0124_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/ttb_time [6]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1265_  (.D(\u_regs/_0123_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_0_0_clk),
    .Q(\u_regs/ttb_time [7]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1266_  (.D(\u_regs/_0122_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_time [8]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1267_  (.D(\u_regs/_0121_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/ttb_time [9]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1268_  (.D(\u_regs/_0120_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_3_0_clk),
    .Q(\u_regs/ttb_time [10]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1269_  (.D(\u_regs/_0119_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_3_0_clk),
    .Q(\u_regs/ttb_time [11]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1270_  (.D(\u_regs/_0118_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_time [12]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1271_  (.D(\u_regs/_0117_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(\u_regs/ttb_time [13]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1272_  (.D(\u_regs/_0116_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_3_0_clk),
    .Q(\u_regs/ttb_time [14]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1273_  (.D(\u_regs/_0088_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_time [15]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1274_  (.D(\u_regs/_0115_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_7_0_clk),
    .Q(\u_regs/pw_cnt [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1275_  (.D(\u_regs/_0114_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_7_0_clk),
    .Q(\u_regs/pw_cnt [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1276_  (.D(\u_regs/_0113_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_7_0_clk),
    .Q(\u_regs/pw_cnt [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1277_  (.D(\u_regs/_0111_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_7_0_clk),
    .Q(\u_regs/pw_cnt [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1278_  (.D(\u_regs/_0110_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_7_0_clk),
    .Q(\u_regs/pw_cnt [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1279_  (.D(\u_regs/_0109_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_5_0_clk),
    .Q(\u_regs/pw_cnt [5]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1280_  (.D(\u_regs/_0106_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_7_0_clk),
    .Q(\u_regs/pw_cnt [6]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1281_  (.D(\u_regs/_0105_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_5_0_clk),
    .Q(\u_regs/pw_cnt [7]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1282_  (.D(\u_regs/_0104_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_5_0_clk),
    .Q(\u_regs/pw_cnt [8]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1283_  (.D(\u_regs/_0103_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_5_0_clk),
    .Q(\u_regs/pw_cnt [9]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1284_  (.D(\u_regs/_0102_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_5_0_clk),
    .Q(\u_regs/pw_cnt [10]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1285_  (.D(\u_regs/_0101_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_5_0_clk),
    .Q(\u_regs/pw_cnt [11]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1286_  (.D(\u_regs/_0095_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_5_0_clk),
    .Q(\u_regs/pw_cnt [12]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1287_  (.D(\u_regs/_0094_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/pw_cnt [13]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1288_  (.D(\u_regs/_0093_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_4_0_clk),
    .Q(\u_regs/pw_cnt [14]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1289_  (.D(\u_regs/_0089_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_4_0_clk),
    .Q(\u_regs/pw_cnt [15]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1290_  (.D(\u_regs/_0090_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_14_0_clk),
    .Q(\u_regs/dat [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1291_  (.D(\u_regs/_0087_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/dat [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1292_  (.D(\u_regs/_0086_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_12_0_clk),
    .Q(\u_regs/dat [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1293_  (.D(\u_regs/_0085_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/dat [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1294_  (.D(\u_regs/_0084_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/dat [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1295_  (.D(\u_regs/_0083_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/dat [5]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1296_  (.D(\u_regs/_0082_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_4_0_clk),
    .Q(\u_regs/dat [6]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1297_  (.D(\u_regs/_0107_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/dat [7]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1298_  (.D(\u_regs/_0108_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(\u_regs/rdata ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1299_  (.D(\u_regs/_0112_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(\u_regs/ttb_cens ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1300_  (.D(\u_regs/_0067_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_12_0_clk),
    .Q(\u_regs/pw_r [8]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1301_  (.D(\u_regs/_0066_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/pw_r [9]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1302_  (.D(\u_regs/_0065_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/pw_r [10]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1303_  (.D(\u_regs/_0064_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/pw_r [11]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1304_  (.D(\u_regs/_0063_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/pw_r [12]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1305_  (.D(\u_regs/_0062_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_1_0_clk),
    .Q(\u_regs/pw_r [13]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1306_  (.D(\u_regs/_0061_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_3_0_clk),
    .Q(\u_regs/pw_r [14]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1307_  (.D(\u_regs/_0034_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_3_0_clk),
    .Q(\u_regs/pw_r [15]));
 gf180mcu_fd_sc_mcu7t5v0__dffsnq_1 \u_regs/_1308_  (.D(\u_regs/_0060_ ),
    .SETN(\u_regs/net30 ),
    .CLK(clknet_4_7_0_clk),
    .Q(\u_regs/pw_r [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1309_  (.D(\u_regs/_0059_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/pw_r [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1310_  (.D(\u_regs/_0057_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_12_0_clk),
    .Q(\u_regs/pw_r [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1311_  (.D(\u_regs/_0056_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_7_0_clk),
    .Q(\u_regs/pw_r [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1312_  (.D(\u_regs/_0055_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/pw_r [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1313_  (.D(\u_regs/_0053_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/pw_r [5]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1314_  (.D(\u_regs/_0052_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_4_0_clk),
    .Q(\u_regs/pw_r [6]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1315_  (.D(\u_regs/_0011_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_6_0_clk),
    .Q(\u_regs/pw_r [7]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1316_  (.D(\u_regs/_0049_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/rd_byte [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1317_  (.D(\u_regs/_0048_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/rd_byte [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1318_  (.D(\u_regs/_0047_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_12_0_clk),
    .Q(\u_regs/rd_byte [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1319_  (.D(\u_regs/_0046_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/rd_byte [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1320_  (.D(\u_regs/_0044_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_12_0_clk),
    .Q(\u_regs/rd_byte [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1321_  (.D(\u_regs/_0042_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/rd_byte [5]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1322_  (.D(\u_regs/_0041_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/rd_byte [6]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1323_  (.D(\u_regs/_0058_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_7_0_clk),
    .Q(\u_regs/rd_byte [7]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1324_  (.D(\u_regs/_0096_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/miso_r ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1325_  (.D(\u_regs/_0039_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_8_0_clk),
    .Q(\u_regs/ttb_cnt [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1326_  (.D(\u_regs/_0038_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_8_0_clk),
    .Q(\u_regs/ttb_cnt [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1327_  (.D(\u_regs/_0036_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_8_0_clk),
    .Q(\u_regs/ttb_cnt [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1328_  (.D(\u_regs/_0035_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_cnt [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1329_  (.D(\u_regs/_0016_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_cnt [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1330_  (.D(\u_regs/_0005_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_cnt [5]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1331_  (.D(\u_regs/_0004_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_cnt [6]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1332_  (.D(\u_regs/_0003_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_0_0_clk),
    .Q(\u_regs/ttb_cnt [7]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1333_  (.D(\u_regs/_0132_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_0_0_clk),
    .Q(\u_regs/ttb_cnt [8]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1334_  (.D(\u_regs/_0092_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_0_0_clk),
    .Q(\u_regs/ttb_cnt [9]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1335_  (.D(\u_regs/_0091_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_cnt [10]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1336_  (.D(\u_regs/_0081_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_2_0_clk),
    .Q(\u_regs/ttb_cnt [11]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1337_  (.D(\u_regs/_0080_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_8_0_clk),
    .Q(\u_regs/ttb_cnt [12]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1338_  (.D(\u_regs/_0079_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_8_0_clk),
    .Q(\u_regs/ttb_cnt [13]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1339_  (.D(\u_regs/_0078_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/ttb_cnt [14]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1340_  (.D(\u_regs/_0077_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/ttb_cnt [15]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1341_  (.D(\u_regs/_0097_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/ttb_cnt [16]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1342_  (.D(\u_regs/_0098_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(\u_regs/ttb_end_det ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1343_  (.D(\u_regs/_0099_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(\u_regs/ttb_first ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1344_  (.D(\u_regs/_0075_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/rd_cnt [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1345_  (.D(\u_regs/_0074_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/rd_cnt [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1346_  (.D(\u_regs/_0073_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/rd_cnt [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1347_  (.D(\u_regs/_0072_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/rd_cnt [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1348_  (.D(\u_regs/_0071_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/rd_cnt [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1349_  (.D(\u_regs/_0070_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/rd_cnt [5]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1350_  (.D(\u_regs/_0069_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/rd_cnt [6]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1351_  (.D(\u_regs/_0100_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_8_0_clk),
    .Q(\u_regs/rd_cnt [7]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1352_  (.D(\u_regs/_0050_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/bitcnt [0]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1353_  (.D(\u_regs/_0076_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_12_0_clk),
    .Q(\u_regs/bitcnt [1]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1354_  (.D(\u_regs/_0068_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/bitcnt [2]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1355_  (.D(\u_regs/_0051_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_13_0_clk),
    .Q(\u_regs/bitcnt [3]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1356_  (.D(\u_regs/_0133_ ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/bitcnt [4]));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1357_  (.D(\u_regs/_0134_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_3_0_clk),
    .Q(\u_regs/prog_done ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1358_  (.D(\u_regs/_0000_ ),
    .RN(\u_regs/net30 ),
    .CLK(clknet_4_12_0_clk),
    .Q(net13));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1359_  (.D(\u_regs/_0002_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_9_0_clk),
    .Q(net12));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1360_  (.D(\u_regs/_0001_ ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(\u_regs/rd_busy ));
 gf180mcu_fd_sc_mcu7t5v0__dffsnq_1 \u_regs/_1361_  (.D(cs_n),
    .SETN(\u_regs/rst_s ),
    .CLK(clknet_4_14_0_clk),
    .Q(\u_regs/cs_1 ));
 gf180mcu_fd_sc_mcu7t5v0__dffsnq_1 \u_regs/_1362_  (.D(\u_regs/cs_1 ),
    .SETN(\u_regs/rst_s ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/cs_2 ));
 gf180mcu_fd_sc_mcu7t5v0__dffsnq_1 \u_regs/_1363_  (.D(\u_regs/cs_2 ),
    .SETN(\u_regs/rst_s ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/cs_d ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1364_  (.D(sclk),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_14_0_clk),
    .Q(\u_regs/sck_1 ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1365_  (.D(\u_regs/sck_1 ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/sck_2 ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1366_  (.D(\u_regs/sck_2 ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_15_0_clk),
    .Q(\u_regs/sck_d ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1367_  (.D(mosi),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_14_0_clk),
    .Q(\u_regs/mosi_1 ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1368_  (.D(\u_regs/mosi_1 ),
    .RN(\u_regs/rst_s ),
    .CLK(clknet_4_14_0_clk),
    .Q(\u_regs/mosi_2 ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1369_  (.D(sense_in),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(\u_regs/sns_1 ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1370_  (.D(\u_regs/sns_1 ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_11_0_clk),
    .Q(\u_regs/sns_2 ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1371_  (.D(bd_detect),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/bd_1 ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1372_  (.D(\u_regs/bd_1 ),
    .RN(\u_regs/net29 ),
    .CLK(clknet_4_10_0_clk),
    .Q(\u_regs/bd_2 ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \u_regs/_1373_  (.D(\u_regs/_0609_ ),
    .RN(rst_n),
    .CLK(clknet_4_14_0_clk),
    .Q(\u_regs/rs1 ));
 gf180mcu_fd_sc_mcu7t5v0__dffrnq_4 \u_regs/_1374_  (.D(\u_regs/rs1 ),
    .RN(rst_n),
    .CLK(clknet_4_14_0_clk),
    .Q(\u_regs/rst_s ));
 gf180mcu_fd_sc_mcu7t5v0__tieh \u_regs/_1375_  (.Z(\u_regs/_0609_ ));
 gf180mcu_fd_sc_mcu7t5v0__tieh \u_regs/_1376_  (.Z(\u_regs/_0610_ ));
 gf180mcu_fd_sc_mcu7t5v0__tiel \u_regs/_1377_  (.ZN(\u_regs/_0611_ ));
 gf180mcu_fd_sc_mcu7t5v0__tiel \u_regs/_1378_  (.ZN(\u_regs/_0612_ ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place20  (.I(\u_regs/_0550_ ),
    .Z(\u_regs/net20 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place21  (.I(\u_regs/_0334_ ),
    .Z(\u_regs/net21 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place22  (.I(\u_regs/_0266_ ),
    .Z(\u_regs/net22 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place23  (.I(\u_regs/_0245_ ),
    .Z(\u_regs/net23 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place24  (.I(\u_regs/_0233_ ),
    .Z(\u_regs/net24 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_12 \u_regs/place25  (.I(\u_regs/_0233_ ),
    .Z(\u_regs/net25 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place26  (.I(\u_regs/_0338_ ),
    .Z(\u_regs/net26 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place27  (.I(\u_regs/_0274_ ),
    .Z(\u_regs/net27 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place28  (.I(\u_regs/_0262_ ),
    .Z(\u_regs/net28 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_12 \u_regs/place29  (.I(\u_regs/rst_s ),
    .Z(\u_regs/net29 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place30  (.I(\u_regs/rst_s ),
    .Z(\u_regs/net30 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place31  (.I(\u_regs/rd_busy ),
    .Z(\u_regs/net31 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place34  (.I(\u_regs/bitcnt [4]),
    .Z(\u_regs/net34 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place35  (.I(\u_regs/bitcnt [2]),
    .Z(\u_regs/net35 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place36  (.I(\u_regs/bitcnt [1]),
    .Z(\u_regs/net36 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place37  (.I(\u_regs/bitcnt [0]),
    .Z(\u_regs/net37 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place38  (.I(\u_regs/ttb_cnt [13]),
    .Z(\u_regs/net38 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place39  (.I(\u_regs/ttb_cnt [1]),
    .Z(\u_regs/net39 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place40  (.I(\u_regs/ttb_cnt [0]),
    .Z(\u_regs/net40 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place41  (.I(\u_regs/dat [0]),
    .Z(\u_regs/net41 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place42  (.I(\u_regs/cmd [2]),
    .Z(\u_regs/net42 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/place43  (.I(\u_regs/cmd [0]),
    .Z(\u_regs/net43 ));
 gf180mcu_fd_sc_mcu7t5v0__buf_8 \u_regs/rebuffer44  (.I(\u_regs/_0270_ ),
    .Z(\u_regs/net44 ));
 gf180mcu_fd_sc_mcu7t5v0__inv_2 \u_row_dec/_2_  (.I(row_sel[0]),
    .ZN(\u_row_dec/_0_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_2 \u_row_dec/_3_  (.A1(dec_en),
    .A2(\u_row_dec/_0_ ),
    .A3(row_sel[1]),
    .Z(row_onehot[2]));
 gf180mcu_fd_sc_mcu7t5v0__inv_2 \u_row_dec/_4_  (.I(row_sel[1]),
    .ZN(\u_row_dec/_1_ ));
 gf180mcu_fd_sc_mcu7t5v0__and3_2 \u_row_dec/_5_  (.A1(dec_en),
    .A2(row_sel[0]),
    .A3(\u_row_dec/_1_ ),
    .Z(row_onehot[1]));
 gf180mcu_fd_sc_mcu7t5v0__and3_2 \u_row_dec/_6_  (.A1(dec_en),
    .A2(\u_row_dec/_0_ ),
    .A3(\u_row_dec/_1_ ),
    .Z(row_onehot[0]));
 assign prog_en = prog_en32;
 assign pump_en = pump_en33;
endmodule
