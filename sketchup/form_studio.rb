require 'sketchup.rb'
require 'extensions.rb'

module FormStudioLocal
  unless file_loaded?(__FILE__)
    extension = SketchupExtension.new('FORM Studio', 'form_studio/main')
    extension.description = 'Render the current perspective locally with Cycles and optional SDXL.'
    extension.version = '0.3.0'
    extension.creator = 'FORM'
    Sketchup.register_extension(extension, true)
    file_loaded(__FILE__)
  end
end
