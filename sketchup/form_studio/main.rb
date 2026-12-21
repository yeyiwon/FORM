require 'sketchup.rb'
require 'json'
require 'base64'
require 'tmpdir'
require 'fileutils'

module FormStudioLocal
  extend self
  ROOT = File.expand_path(__dir__).freeze

  def view_camera(view, options)
    cam = view.camera
    raise '원근 투시 카메라를 사용해 주세요.' unless cam.perspective?
    if cam.respond_to?(:is_2d?) && cam.is_2d?
      raise '2점 투시는 아직 지원하지 않습니다. 일반 원근 투시를 선택하세요.'
    end
    aspect = view.vpwidth.to_f / view.vpheight
    if cam.aspect_ratio > 0 && (cam.aspect_ratio - aspect).abs > 0.002
      raise '카메라 종횡비를 뷰포트에 맞춰 주세요.'
    end
    raise '뷰포트 비율을 1:3 ~ 3:1로 맞춰 주세요.' unless aspect.between?(1.0/3, 3)
    fov = cam.fov
    fov = Math.atan(Math.tan(fov * Math::PI / 360) / aspect) * 360 / Math::PI unless cam.fov_is_height?
    raise '세로 화각을 10~120° 범위로 맞춰 주세요.' unless fov.between?(10,120)
    long = options['fine'] ? 1536 : 768
    light = {'day'=>[0.85,0.82,0], 'soft'=>[0.52,0.72,0.2], 'evening'=>[0.12,1.08,-0.35]}.fetch(options['light'])
    xyz = lambda { |v| [v.x.to_f, v.z.to_f, -v.y.to_f] }
    {width: (long * [1,aspect].min).round, height: (long / [1,aspect].max).round,
     eye: xyz.call(cam.eye).map { |v| v * 0.0254 }, forward: xyz.call(cam.direction.normalize),
     right: xyz.call(cam.direction.cross(cam.up).normalize), fov: fov, samples: options['fine'] ? 32 : 6,
     day: light[0], lamps: light[1], ev: light[2]}
  end

  def send_panel(name, data)
    @panel.execute_script("FORM.#{name}(#{JSON.generate(data)})") if @panel && @panel.visible?
  end

  def image_data(path)
    'data:image/png;base64,' + Base64.strict_encode64(File.binread(path))
  end

  def capture(options)
    view = Sketchup.active_model.active_view
    camera = view_camera(view, options)
    dir = Dir.mktmpdir('form-view')
    begin
      path = File.join(dir,'view.png')
      ok = view.write_image(filename: path, width: camera[:width], height: camera[:height], antialias: true)
      raise '현재 화면 캡처 실패' unless ok
      send_panel('preview', {src:image_data(path), width:camera[:width],height:camera[:height]})
    ensure
      FileUtils.remove_entry_secure(dir)
    end
    camera
  end

  def tools
    windows = Sketchup.platform == :platform_win
    blender = ENV['FORM_BLENDER'] || (windows ?
      File.join(ENV.fetch('ProgramFiles','C:/Program Files'),'Blender Foundation/Blender 5.2/blender.exe') :
      '/Applications/Blender.app/Contents/MacOS/Blender')
    if windows && !ENV['FORM_BLENDER'] && !File.file?(blender) && ENV['LOCALAPPDATA']
      blender=File.join(ENV['LOCALAPPDATA'],'FORM/blender-5.2.6-windows-x64/blender.exe')
    end
    python = File.expand_path(windows ? '5.2/python/bin/python.exe' : '../Resources/5.2/python/bin/python3.13',File.dirname(blender))
    unless File.file?(blender) && File.file?(python)
      raise 'Blender 5.2를 기본 위치에 설치하거나 FORM_BLENDER를 지정하세요.'
    end
    [blender,python]
  end

  def ai_home
    home = ENV['FORM_AI_HOME'] || Sketchup.read_default('FORMStudio','ai_home',File.join(Dir.home,'.form-local','sdxl-v1'))
    unless File.directory?(File.join(home,'base')) && File.directory?(File.join(home,'edge'))
      home=UI.select_directory(title:'신뢰하는 로컬 AI 폴더 선택 · env, base, edge 필요')
      raise '로컬 AI 폴더가 없습니다. Cycles로 먼저 렌더하세요.' unless home && %w[env base edge].all? { |d| File.directory?(File.join(home,d)) }
      Sketchup.write_default('FORMStudio','ai_home',home)
    end
    home
  end

  def render(options)
    raise '이미 렌더링 중입니다.' if @pid
    blender,python=tools
    env={'FORM_BLENDER'=>blender}
    env['FORM_AI_HOME']=ai_home if options['ai']
    camera=capture(options)
    temp=Dir.mktmpdir('form-render')
    begin
      model=File.join(temp,'model.skp')
      raise 'SKP 복사본을 만들 수 없습니다.' unless Sketchup.active_model.save_copy(model)
      pose=File.join(temp,'camera.json')
      File.write(pose,JSON.generate(camera))
      prompt=options['prompt'].to_s.strip[0,300]
      args=[python,'-EsB',File.join(ROOT,'start.py'),'render',model,'--camera',pose,
            '--output',File.join(temp,'result'),"--prompt=#{prompt}"]
      args << '--ai' if options['ai']
      @pid=Process.spawn(env,*args,out:File.join(temp,'run.log'),err:[:child,:out])
      @job=temp
    rescue StandardError
      FileUtils.remove_entry_secure(temp)
      raise
    end
    send_panel('busy',true)
    @timer=UI.start_timer(0.75,true) { poll }
  end

  def poll
    return unless @pid
    done=Process.waitpid2(@pid,Process::WNOHANG)
    return unless done
    UI.stop_timer(@timer)
    @pid=nil
    begin
      result=File.join(@job,'result')
      unless done[1].success? && File.file?(File.join(result,'render.png'))
        raise '렌더 실패 · Blender와 모델을 확인하세요. 로컬 AI를 꺼서 다시 시도할 수 있습니다.'
      end
      @png=File.binread(File.join(result,'render.png'))
      @prompt=File.binread(File.join(result,'prompt.txt'))
      info=JSON.parse(File.read(File.join(result,'report.json')))
      send_panel('result',{src:'data:image/png;base64,'+Base64.strict_encode64(@png),device:info['device'],ai:info['ai']})
    rescue StandardError => e
      send_panel('error',e.message)
    ensure
      FileUtils.remove_entry_secure(@job)
      @job=nil
    end
  end

  def save(kind)
    data=kind=='png' ? @png : @prompt
    return unless data
    dest=UI.savepanel('FORM 저장',nil,kind=='png' ? 'FORM-render.png' : 'FORM-prompt.txt')
    return unless dest
    File.open(dest,'wbx') { |f| f.write(data) }
  rescue Errno::EEXIST
    UI.messagebox('기존 파일 보호를 위해 새 이름으로 저장해 주세요.')
  end

  def open_panel
    return @panel.bring_to_front if @panel && @panel.visible?
    @panel=UI::HtmlDialog.new(dialog_title:'FORM Studio',width:432,height:755,min_width:355,min_height:540,
      preferences_key:'FORMStudio.Panel',resizable:true,scrollable:true,style:UI::HtmlDialog::STYLE_DIALOG)
    @panel.set_file(File.join(ROOT,'panel.html'))
    @panel.add_action_callback('form') do |_,action,options|
      begin
        case action
        when 'preview'
          if @pid
            send_panel('busy',true)
          else
            capture(options)
          end
        when 'render' then render(options)
        when 'save' then save(options)
        end
      rescue StandardError => e
        send_panel('error',e.message)
      end
    end
    @panel.set_on_closed { @panel=nil }
    @panel.show
  end
  unless file_loaded?(__FILE__)
    UI.menu('Extensions').add_item('FORM Studio') { open_panel }
    file_loaded(__FILE__)
  end
end
