from flask import (render_template, url_for, flash,
                   redirect, request, abort)
from flask_login import current_user, login_required
from webapp import db
from webapp.orders.constants import USER_ROLE_USER
from webapp.posts import posts
from webapp.model.db import Post
from webapp.posts.forms import PostForm
from webapp.users.utils import role_required



@posts.route("/post/new", methods=['GET', 'POST'])
@login_required
@role_required(USER_ROLE_USER)
def new_post():
    form = PostForm()
    if form.validate_on_submit():
        post = Post(title=form.title.data, content=form.content.data, author=current_user)
        db.session.add(post)
        db.session.commit()
        flash('Dein Eintrag ist jetzt unter Neuigkeiten zu finden.', 'success')
        return redirect(url_for('main.home'))
    return render_template('create_post.html', title='Neuigkeit veröffentlichen',
                           form=form, legend='Neuigkeit veröffentlichen')


@posts.route("/post/<int:post_id>")
@login_required
@role_required(USER_ROLE_USER)
def post(post_id):
    post = Post.query.get_or_404(post_id)
    return render_template('post.html', title=post.title, post=post)


@posts.route("/post/<int:post_id>/update", methods=['GET', 'POST'])
@login_required
@role_required(USER_ROLE_USER)
def update_post(post_id):
    post = Post.query.get_or_404(post_id)
    if post.author != current_user:
        abort(403)
    form = PostForm()
    if form.validate_on_submit():
        post.title = form.title.data
        post.content = form.content.data
        db.session.commit()
        flash('Dein Eintrag wurde aktualisiert.', 'success')
        return redirect(url_for('posts.post', post_id=post.id))
    elif request.method == 'GET':
        form.title.data = post.title
        form.content.data = post.content
    return render_template('create_post.html', title='Eintrag aktualisieren',
                           form=form, legend='Eintrag aktualisieren')


@posts.route("/post/<int:post_id>/delete", methods=['POST'])
@login_required
@role_required(USER_ROLE_USER)
def delete_post(post_id):
    post = Post.query.get_or_404(post_id)
    if post.author != current_user:
        abort(403)
    db.session.delete(post)
    db.session.commit()
    flash('Dein Eintrag wurde gelöscht.', 'success')
    return redirect(url_for('main.home'))
